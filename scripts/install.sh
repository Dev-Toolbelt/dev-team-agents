#!/bin/bash
# install.sh — Installs or updates dev-team-agents at the PROJECT level.
#
# Run this script from your project root. It installs agents and skills
# into .claude/ inside your project (not globally into ~/.claude/).
#
# Usage (from project root):
#   curl -sSL https://raw.githubusercontent.com/Dev-Toolbelt/dev-team-agents/main/scripts/install.sh | bash
#   bash <(curl -sSL ...) v1.2.0                       # specific version
#   .dev-team-agents/scripts/install.sh latest  # update after first install
#
# What it does:
#   1. Resolves the requested version via the GitHub API
#   2. Downloads and extracts the release tarball (no .git folder)
#   3. Symlinks agents/ to .claude/agents/dev-team/
#   4. Symlinks each skill to .claude/skills/<skill-name>/
#   5. Configures the update-check hook in .claude/settings.json
#   6. Ensures .gitattributes enforces LF line endings for shell scripts
#   7. Records the installed version

set -euo pipefail

# ── A v3-bound project is never installed over (ADR-0071) ─────────────────────
# `project.json` is what makes a project v3; a v2 install never has one. This
# installer replaces `.dev-team-agents/` wholesale, which would take the bind's
# pointers and that file with it. The first call below is the first thing the
# script does: no download, no write and no sourced file comes before it. It is
# inline rather than scripts/lib/bound-project-guard.sh because this script
# usually runs from a temp file or a pipe, with no lib/ beside it. Session-start
# hooks from releases that predate the guard in update-check.sh fetch THIS file,
# so this check is the one that protects them. No environment override.
#
# Anything at that path counts — a regular file, a link (dangling included), a
# directory: a damaged bind is still a bind. The git top-level is checked as
# well as the current directory, so a run from a subfolder of a bound project
# does not plant a v2 tree inside it.
_dta_bound_at() {
    [ -e "$1/.dev-team-agents/project.json" ] || [ -L "$1/.dev-team-agents/project.json" ]
}
_dta_refuse_if_bound() {
    local _top
    _top="$(git rev-parse --show-toplevel 2>/dev/null || true)"
    if _dta_bound_at "$(pwd)" || { [ -n "$_top" ] && _dta_bound_at "$_top"; }; then
        echo "✗ This project is bound by the devteam CLI (v3); install.sh is the v2 installer." >&2
        echo "  Nothing was changed. Run instead: devteam update" >&2
        exit 2
    fi
}
_dta_refuse_if_bound

# ── Sibling libraries are sourced only from a directory nobody else can write ──
# Only a BASH_SOURCE that names a real file counts as "this installer's
# location". Piped into bash (`curl … | bash`) BASH_SOURCE is empty: a bare
# `${BASH_SOURCE[0]}` is an unbound-variable error under `set -u`, which aborted
# every piped install, and falling back to `.` would source ./lib/*.sh from the
# user's project.
#
# A real file is not enough either. update.sh, rollback.sh and the auto-update
# hook run a downloaded copy as `bash "$(mktemp)"`, so on Linux this script sits
# in /tmp and "the lib/ beside it" is /tmp/lib — a path any local user can
# create. A sibling is therefore sourced only when the script's directory, its
# lib/ and the file itself are owned by the current user and writable by nobody
# else. /tmp fails the ownership test, so a downloaded copy never sources
# anything; a checkout or an installed tree passes it. A checkout made under a
# group-writable umask fails it too and takes the inline fallbacks below, which
# is the intended direction to be wrong in.
_INSTALL_SH_DIR=""
if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "${BASH_SOURCE[0]}" ]; then
    _INSTALL_SH_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fi
_dta_private() {
    local _mode
    [ -O "$1" ] || return 1
    _mode="$(ls -ldL "$1" 2>/dev/null)" || return 1
    [ -n "$_mode" ] || return 1
    # Mode string: character 6 is group-write, character 9 is other-write.
    case "$_mode" in
        ?????w*|????????w*) return 1 ;;
    esac
    return 0
}
# _dta_find_lib <name> — sets _DTA_LIB to the sibling's path when it may be sourced.
_DTA_LIB=""
_dta_find_lib() {
    _DTA_LIB=""
    [ -n "$_INSTALL_SH_DIR" ] || return 1
    [ -f "$_INSTALL_SH_DIR/lib/$1" ] || return 1
    _dta_private "$_INSTALL_SH_DIR" || return 1
    _dta_private "$_INSTALL_SH_DIR/lib" || return 1
    _dta_private "$_INSTALL_SH_DIR/lib/$1" || return 1
    _DTA_LIB="$_INSTALL_SH_DIR/lib/$1"
}

# `python3` resolves to a working Python 3.9+ on Windows Git Bash too (see the file).
if _dta_find_lib python.sh; then
    # shellcheck source=lib/python.sh
    . "$_DTA_LIB"
fi

GITHUB_OWNER="Dev-Toolbelt"
GITHUB_REPO="dev-team-agents"
GITHUB_API="https://api.github.com/repos/${GITHUB_OWNER}/${GITHUB_REPO}"

PROJECT_ROOT="$(pwd)"
INSTALL_DIR="$PROJECT_ROOT/.dev-team-agents"
AGENTS_TARGET="$PROJECT_ROOT/.claude/agents"
SKILLS_TARGET="$PROJECT_ROOT/.claude/skills"
SETTINGS_FILE="$PROJECT_ROOT/.claude/settings.json"
USER_DATA_DIR="$PROJECT_ROOT/.dev-team-agents/user-data"
VERSION="${1:-latest}"

# Git Bash/MSYS: without this, `ln -s` silently writes a copy instead of a link.
case "$(uname -s 2>/dev/null)" in MINGW*|MSYS*) export MSYS=winsymlinks:nativestrict ;; esac

# Source scripts/lib/state.sh for state.json read/write/migrate helpers.
# Resolved relative to this script's own location (not BASH_SOURCE-only
# reliant like strip-tarball.sh, which must come from the freshly-extracted
# tarball): when install.sh is run as the installed
# `.dev-team-agents/scripts/install.sh` copy, this file exists alongside it.
# Under the far more common path — a fresh `curl | bash` install, or
# update.sh's mktemp-downloaded copy of install.sh — it does not exist
# alongside the script, since only install.sh itself is fetched. That path
# still needs a WORKING state_set (Step 9 below writes installed_version
# through it on every run), so the fallback must not be a no-op stub —
# it previously was, and installed_version silently never got written on
# any real install or update.
# Which sibling may be sourced, and why a piped or downloaded copy never
# sources one, is decided by _dta_find_lib above.
if _dta_find_lib state.sh; then
    # shellcheck source=scripts/lib/state.sh
    source "$_DTA_LIB"
else
    state_get() {
        local key="$1"
        local file="${2:-${STATE_FILE:-${USER_DATA_DIR:-.}/state.json}}"
        [ -f "$file" ] || { echo ""; return 0; }
        if command -v python3 >/dev/null 2>&1; then
            python3 - "$file" "$key" <<'PYEOF'
import sys, json
file_path, key = sys.argv[1], sys.argv[2]
try:
    with open(file_path) as f:
        data = json.load(f)
    val = data.get(key, "")
    print("" if val is None else val)
except (json.JSONDecodeError, IOError, FileNotFoundError):
    print("")
PYEOF
        else
            local str_match
            str_match="$(grep -o "\"$key\"[[:space:]]*:[[:space:]]*\"[^\"]*\"" "$file" 2>/dev/null)"
            if [ -n "$str_match" ]; then
                echo "$str_match" | sed -E 's/.*:[[:space:]]*"([^"]*)"/\1/' | head -n1
            else
                grep -o "\"$key\"[[:space:]]*:[[:space:]]*[0-9][0-9]*" "$file" 2>/dev/null \
                    | sed -E 's/.*:[[:space:]]*([0-9]+)/\1/' | head -n1
            fi
        fi
    }
    state_set() {
        local key="$1"
        local value="$2"
        local file="${3:-${STATE_FILE:-${USER_DATA_DIR:-.}/state.json}}"
        mkdir -p "$(dirname "$file")"
        if command -v python3 >/dev/null 2>&1; then
            python3 - "$file" "$key" "$value" <<'PYEOF'
import sys, json, os
file_path, key, value = sys.argv[1], sys.argv[2], sys.argv[3]
data = {}
if os.path.exists(file_path):
    try:
        with open(file_path) as f:
            data = json.load(f)
    except (json.JSONDecodeError, IOError):
        data = {}
if value.isdigit():
    data[key] = int(value)
else:
    data[key] = value
with open(file_path, 'w') as f:
    json.dump(data, f, indent=2)
    f.write('\n')
PYEOF
        else
            local tmp
            tmp="$(mktemp)"
            # bash 3.2 has no associative arrays: parallel indexed arrays, keyed by linear scan.
            local -a kv_keys=() kv_vals=()
            local _i _hit

            if [ -f "$file" ]; then
                while IFS=': ' read -r k v; do
                    k="${k//\"/}"
                    v="${v%,}"
                    v="${v//\"/}"
                    if [ -n "$k" ]; then
                        _hit=-1
                        for ((_i = 0; _i < ${#kv_keys[@]}; _i++)); do
                            [ "${kv_keys[$_i]}" = "$k" ] && { _hit=$_i; break; }
                        done
                        if [ "$_hit" -ge 0 ]; then kv_vals[_hit]="$v"; else kv_keys+=("$k"); kv_vals+=("$v"); fi
                    fi
                done < <(grep -o '"[^"]*"[[:space:]]*:[[:space:]]*[^,}]*' "$file" 2>/dev/null)
            fi
            _hit=-1
            for ((_i = 0; _i < ${#kv_keys[@]}; _i++)); do
                [ "${kv_keys[$_i]}" = "$key" ] && { _hit=$_i; break; }
            done
            if [ "$_hit" -ge 0 ]; then kv_vals[_hit]="$value"; else kv_keys+=("$key"); kv_vals+=("$value"); fi
            {
                echo "{"
                local first=true
                for ((_i = 0; _i < ${#kv_keys[@]}; _i++)); do
                    local k="${kv_keys[$_i]}" v="${kv_vals[$_i]}"
                    $first || echo ","
                    first=false
                    if [[ "$v" =~ ^[0-9]+$ ]]; then
                        printf '  "%s": %s' "$k" "$v"
                    else
                        printf '  "%s": "%s"' "$k" "$v"
                    fi
                done
                echo ""
                echo "}"
            } > "$tmp"
            mv "$tmp" "$file"
        fi
    }
    state_migrate_legacy() { :; }
fi

# Self-heal: remove any `.old.*` / `.new.*` swap-artifact directories left
# behind by a previous run that was killed or crashed mid-swap (see Step 2c
# below). These are always transient script-internal copies, never user
# data — the current $INSTALL_DIR (or its restored form) is the only one
# that matters going forward.
for _stray in "$INSTALL_DIR".old.* "$INSTALL_DIR".new.*; do
    [ -d "$_stray" ] && rm -rf "$_stray"
done
unset _stray

echo "dev-team-agents installer (project-level)"
echo "========================================="
echo "Project root: $PROJECT_ROOT"
echo ""

# ── Prerequisites check ──────────────────────────────────────────
if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "  WARNING: not inside a git repository."
    echo "  Run this installer from your project root (where .git lives)."
    echo ""
fi
if ! command -v claude >/dev/null 2>&1; then
    echo "  NOTE: 'claude' command not found."
    echo "  Install Claude Code before using agents: https://claude.ai/code"
    echo ""
fi
if ! command -v python3 >/dev/null 2>&1; then
    echo "  WARNING: python3 not found. It is a prerequisite for dev-team-agents"
    echo "  (used by the render engine and settings.json merges)."
    case "$(uname -s 2>/dev/null)" in
        Darwin) echo "  Install it with: brew install python3" ;;
        Linux)  echo "  Install it with: sudo apt install python3   (Debian/Ubuntu)"
                echo "                or: sudo dnf install python3   (Fedora/RHEL)" ;;
        *)      echo "  On Windows: install from https://www.python.org/downloads/ or run: winget install Python.Python.3" ;;
    esac
    echo "  The installer will continue, but some features will fall back to degraded behavior without it."
    echo ""
fi

# ── HTTP tool detection ───────────────────────────────────────────
if command -v curl >/dev/null 2>&1; then
    HTTP_GET()      { curl -fsSL "$1"; }
    HTTP_GET_FILE() { curl -fsSL -o "$2" "$1"; }
elif command -v wget >/dev/null 2>&1; then
    HTTP_GET()      { wget -qO- "$1"; }
    HTTP_GET_FILE() { wget -qO "$2" "$1"; }
else
    echo "ERROR: curl or wget is required but neither was found." >&2
    exit 1
fi

# ── Temp workspace and failure-safe cleanup ───────────────────────
# Everything downloaded or extracted lives under TMP_DIR.
#
# The installation swap (Step 2c) never deletes the current installation
# before the replacement is in place: the old tree is *renamed aside* and is
# only removed once the new tree has been renamed into position. _cleanup()
# is the safety net — if the process dies between those two renames it puts
# the old tree back, so the project is never left without an installation.
TMP_DIR=$(mktemp -d)
NEW_DIR=""            # staged new installation (sibling of INSTALL_DIR)
OLD_DIR=""            # previous installation, moved aside during the swap
SWAP_DONE=false

# Retries a directory rename a few times before giving up. On Windows a
# `mv` of a directory can fail transiently with a permission/lock error when
# antivirus real-time scanning or an editor/terminal still holds a handle on
# a file inside it — most of these clear within a second or two on their own.
_mv_retry() {
    local src="$1" dst="$2" attempt=0 max_attempts=5
    while [ "$attempt" -lt "$max_attempts" ]; do
        if mv "$src" "$dst" 2>/dev/null; then
            return 0
        fi
        attempt=$((attempt + 1))
        sleep 1
    done
    return 1
}

# Same as _mv_retry, with a copy+delete fallback for filesystems where a
# whole-directory rename is unreliable even with nothing locked — notably
# WSL's DrvFs (any /mnt/<drive>/... path), where rename() on a directory can
# fail with EPERM regardless of retries, but a plain copy succeeds fine.
_mv_or_copy() {
    local src="$1" dst="$2"
    if _mv_retry "$src" "$dst"; then
        return 0
    fi
    rm -rf "$dst"
    mkdir -p "$dst"
    if cp -R "$src/." "$dst/" 2>/dev/null; then
        rm -rf "$src"
        return 0
    fi
    rm -rf "$dst"
    return 1
}

_cleanup() {
    local _rc=$?
    if [ "$SWAP_DONE" != true ] && [ -n "$OLD_DIR" ] && [ -d "$OLD_DIR" ]; then
        if [ ! -e "$INSTALL_DIR" ]; then
            if _mv_or_copy "$OLD_DIR" "$INSTALL_DIR"; then
                echo "" >&2
                echo "→ Install failed (exit $_rc). Previous installation restored." >&2
            else
                echo "" >&2
                echo "ERROR: install failed AND the previous installation could not be" >&2
                echo "       restored automatically. It is intact at:" >&2
                echo "         $OLD_DIR" >&2
                echo "       Restore it with:" >&2
                echo "         mv \"$OLD_DIR\" \"$INSTALL_DIR\"" >&2
            fi
        else
            echo "" >&2
            echo "NOTE: a copy of the previous installation was left at:" >&2
            echo "        $OLD_DIR" >&2
        fi
    elif [ "$SWAP_DONE" = true ] && [ -n "$OLD_DIR" ] && [ -d "$OLD_DIR" ]; then
        # Swap already succeeded — OLD_DIR is a spare copy, not a safety net.
        # Try to remove it now; if that fails (locked file, permissions), warn
        # loudly instead of swallowing the error, so it never turns into
        # silent, permanent leftover junk in the project root.
        if ! rm -rf "$OLD_DIR" 2>/dev/null; then
            echo "" >&2
            echo "WARNING: could not remove the old installation backup at:" >&2
            echo "           $OLD_DIR" >&2
            echo "         It is safe to delete manually:" >&2
            echo "           rm -rf \"$OLD_DIR\"" >&2
            echo "         The next install/update will also clean it up automatically." >&2
        fi
    fi
    if [ -n "$NEW_DIR" ] && [ -d "$NEW_DIR" ]; then rm -rf "$NEW_DIR" 2>/dev/null || true; fi
    if [ -n "$TMP_DIR" ] && [ -d "$TMP_DIR" ]; then rm -rf "$TMP_DIR" 2>/dev/null || true; fi
    return $_rc
}
trap _cleanup EXIT

# Surface the real reason an HTTP request failed instead of swallowing it.
# Reads a captured stderr log and prints up to 5 unique lines, indented.
_print_http_error() {
    local _file="$1"
    local _indent="${2:-  }"
    [ -f "$_file" ] && [ -s "$_file" ] || return 0
    echo "${_indent}Reported by the HTTP client:" >&2
    awk 'NF && !seen[$0]++' "$_file" | head -5 | sed "s|^|${_indent}  |" >&2
    return 0
}

# ── Step 1: Resolve version via GitHub API ────────────────────────
_API_ERR="$TMP_DIR/github-api.err"

if [ "$VERSION" = "latest" ]; then
    _releases_json=$(HTTP_GET "${GITHUB_API}/releases/latest" 2>>"$_API_ERR" || true)
    RESOLVED=$(echo "$_releases_json" \
        | grep '"tag_name"' | head -1 \
        | sed 's/.*"tag_name": *"\([^"]*\)".*/\1/' || true)

    # Fallback: tags list (repo has tags but no formal release)
    if [ -z "$RESOLVED" ]; then
        _tags_json=$(HTTP_GET "${GITHUB_API}/tags" 2>>"$_API_ERR" || true)
        RESOLVED=$(echo "$_tags_json" \
            | grep '"name"' | head -1 \
            | sed 's/.*"name": *"\([^"]*\)".*/\1/' || true)
    fi

    # Fallback: main branch (no tags yet, or the API is unreachable/rate-limited)
    if [ -z "$RESOLVED" ]; then
        echo "→ Could not resolve a release tag from the GitHub API. Using main branch."
        _print_http_error "$_API_ERR" "  "
        RESOLVED="main"
    else
        echo "→ Installing latest: $RESOLVED"
    fi
else
    echo "→ Installing version: $VERSION"
    RESOLVED="$VERSION"
fi

# ── Step 2: Download and extract tarball ──────────────────────────
if [ "$RESOLVED" = "main" ]; then
    TARBALL_URL="https://github.com/${GITHUB_OWNER}/${GITHUB_REPO}/archive/refs/heads/main.tar.gz"
else
    TARBALL_URL="https://github.com/${GITHUB_OWNER}/${GITHUB_REPO}/archive/refs/tags/${RESOLVED}.tar.gz"
fi

TMP_TAR="$TMP_DIR/archive.tar.gz"
_DL_ERR="$TMP_DIR/download.err"

set +e
HTTP_GET_FILE "$TARBALL_URL" "$TMP_TAR" 2>"$_DL_ERR"
_DL_RC=$?
set -e

if [ "$_DL_RC" -ne 0 ]; then
    echo "ERROR: failed to download the release tarball (HTTP client exit $_DL_RC)." >&2
    echo "  URL: $TARBALL_URL" >&2
    _print_http_error "$_DL_ERR" "  "
    _EXISTING_VERSION="$(state_get installed_version "$USER_DATA_DIR/state.json")"
    if [ -n "$_EXISTING_VERSION" ]; then
        echo "→ Keeping the existing installation ($_EXISTING_VERSION)." >&2
        exit 0
    fi
    exit 1
fi

mkdir -p "$TMP_DIR/extracted"
_TAR_ERR="$TMP_DIR/extract.err"
if ! tar -xzf "$TMP_TAR" -C "$TMP_DIR/extracted" 2>"$_TAR_ERR"; then
    echo "ERROR: could not extract the downloaded archive." >&2
    echo "  URL: $TARBALL_URL" >&2
    echo "  The download may be truncated, or the server returned an error page." >&2
    _print_http_error "$_TAR_ERR" "  "
    exit 1
fi

EXTRACTED_ROOT=$(find "$TMP_DIR/extracted" -maxdepth 1 -mindepth 1 -type d | head -1)
if [ -z "$EXTRACTED_ROOT" ]; then
    echo "ERROR: Tarball extraction produced no directory." >&2
    exit 1
fi

# Preserve last-check timestamp across installs
PREV_CHECK=""
PREV_CHECK="$(state_get last_update_check "$USER_DATA_DIR/state.json")"

# Replace existing installation (handles tarball and legacy git-clone installs).
mkdir -p "$(dirname "$INSTALL_DIR")"

# Allowlist: only these top-level entries are distributed to users
KEEP_ROOT=(agents scripts skills templates commands plugins)

# The three globs together are every root entry, dot-prefixed ones included.
# `/*` alone skips those, so the allowlist never applied to them and whatever
# dotfile the repository gained next shipped unless strip-tarball.sh happened
# to name it. Nothing dot-prefixed at the archive root belongs in a project.
for item in "$EXTRACTED_ROOT"/* "$EXTRACTED_ROOT"/.[!.]* "$EXTRACTED_ROOT"/..?*; do
    # An unmatched glob stays as its own literal text.
    if [ ! -e "$item" ] && [ ! -L "$item" ]; then continue; fi
    name=$(basename "$item")
    keep=false
    for k in "${KEEP_ROOT[@]}"; do
        [ "$name" = "$k" ] && keep=true && break
    done
    # `if`, not `[ … ] && rm -rf …`: as an AND-list this is the loop body's last
    # command, so on a KEPT entry it returns 1 and the loop returns 1. At top
    # level with code after it that status is harmlessly discarded, which is why
    # this has always worked here — but wrap this block in a function, or let the
    # loop become the script's last statement, and `set -e` aborts the install.
    if [ "$keep" = false ]; then
        rm -rf "$item"
    fi
done

# Strip repo-only scripts and cross-CLI plumbing inside the kept trees. Root
# dotfiles are already gone (the loop above); apply_strip still names them, as
# the backstop for a caller that strips without the allowlist. The exact list lives in
# scripts/lib/strip-tarball.sh so the slim-shape CI contract test
# (.github/scripts/ci/slim-bootstrap.sh) sources the SAME rules without duplication.
#
# Source from the extracted tarball, NOT from BASH_SOURCE[0] — when run via
# update.sh (or curl | bash) the script lives in a temp file, but the tarball
# always has strip-tarball.sh at a known path inside EXTRACTED_ROOT.
# shellcheck source=scripts/lib/strip-tarball.sh
source "$EXTRACTED_ROOT/scripts/lib/strip-tarball.sh"
apply_strip "$EXTRACTED_ROOT"

# ── Step 2c: Swap the new installation into place (failure-safe) ──
# Nothing is destroyed before its replacement exists. Order of operations:
#
#   1. stage the new tree as a sibling of the target   (.dev-team-agents.new.$$)
#   2. copy the existing user-data/ into the staged tree
#   3. rename the current installation aside           (.dev-team-agents.old.$$)
#   4. rename the staged tree into place               (same-filesystem rename)
#   5. delete the aside copy — only after step 4 succeeded
#
# Steps 3 and 4 are same-filesystem renames, so each is atomic. A failure at
# any point leaves either the old tree or the new tree in place, never
# nothing, and _cleanup() restores the old tree if we die between 3 and 4.
# Staging as a sibling also means the running script's own directory is
# renamed rather than unlinked, which is what keeps `update.sh` (executing
# from inside the tree being replaced) readable for the rest of its run.
NEW_DIR="$INSTALL_DIR.new.$$"
rm -rf "$NEW_DIR"
_mv_or_copy "$EXTRACTED_ROOT" "$NEW_DIR"

# Carry user data (preferences.json, session-summary.md, telemetry queue, …)
# into the staged tree BEFORE the swap, so it is never the only copy on disk.
if [ -d "$USER_DATA_DIR" ]; then
    rm -rf "$NEW_DIR/user-data"
    cp -R "$USER_DATA_DIR" "$NEW_DIR/user-data"
fi
# ADR-0024: the local credentials file lives at the install root, beside user-data/,
# so it is carried the same way — otherwise the swap below would discard it.
if [ -f "$INSTALL_DIR/credentials.local.json" ] && [ ! -L "$INSTALL_DIR/credentials.local.json" ]; then
    cp -p "$INSTALL_DIR/credentials.local.json" "$NEW_DIR/credentials.local.json"
    chmod 600 "$NEW_DIR/credentials.local.json"
fi

# A bind that appeared while this script was downloading (a `devteam bind` in
# another terminal) is still a bind: check again before the first rename.
_dta_refuse_if_bound

if [ -d "$INSTALL_DIR" ]; then
    [ -d "$INSTALL_DIR/.git" ] && echo "→ Legacy git-based installation detected. Converting to tarball install..."
    OLD_DIR="$INSTALL_DIR.old.$$"
    rm -rf "$OLD_DIR"
    if ! _mv_or_copy "$INSTALL_DIR" "$OLD_DIR"; then
        echo "" >&2
        echo "ERROR: could not move $INSTALL_DIR aside to install the update." >&2
        echo "       Usually a file inside it is locked by another process —" >&2
        echo "       an editor, a terminal cd'd into the folder, or antivirus" >&2
        echo "       real-time scanning (common on Windows right after a" >&2
        echo "       download). On WSL with a project under /mnt/<drive>/...," >&2
        echo "       this can also just be DrvFs being unreliable for this op." >&2
        echo "       Close anything with files open under:" >&2
        echo "         $INSTALL_DIR" >&2
        echo "       then re-run the update. Nothing was changed." >&2
        exit 1
    fi
fi

if ! _mv_or_copy "$NEW_DIR" "$INSTALL_DIR"; then
    echo "" >&2
    echo "ERROR: staged update could not be moved into place (same cause as" >&2
    echo "       above). Close anything with files open under:" >&2
    echo "         $INSTALL_DIR" >&2
    echo "       then re-run the update." >&2
    exit 1
fi
SWAP_DONE=true
NEW_DIR=""
# OLD_DIR (if any) is now just a spare copy, not a safety net — leave it for
# _cleanup() on EXIT to remove, which warns instead of swallowing a failure.

# ── Step 2b: user-data dir and legacy marker migration ────────────
# The distributed tarball carries no user-data/ (runtime state, stripped by the
# KEEP_ROOT allowlist), so a first install must create it.
mkdir -p "$USER_DATA_DIR"

# One-shot, idempotent migration of legacy dotfile markers into state.json.
[ -d "$USER_DATA_DIR" ] && state_migrate_legacy "$USER_DATA_DIR"

# ── Step 3: Create target directories ────────────────────────────
COMMANDS_TARGET="$PROJECT_ROOT/.claude/commands"
mkdir -p "$AGENTS_TARGET"
mkdir -p "$SKILLS_TARGET"
mkdir -p "$COMMANDS_TARGET"

# ── Step 4: Link agents ───────────────────────────────────────────
AGENTS_LINK="$AGENTS_TARGET/dev-team"
if [ ! -L "$AGENTS_LINK" ] && [ ! -e "$AGENTS_LINK" ]; then
    ln -s "../../.dev-team-agents/agents" "$AGENTS_LINK"
    echo "→ Agents linked: .claude/agents/dev-team/"
else
    echo "→ Agents already linked: .claude/agents/dev-team/ (skipped)"
fi

# ── Step 5: Link skills ───────────────────────────────────────────
for SKILL_CATEGORY in "$INSTALL_DIR/skills"/*/; do
    for SKILL_DIR in "$SKILL_CATEGORY"*/; do
        [ -d "$SKILL_DIR" ] || continue
        SKILL_NAME=$(basename "$SKILL_DIR")
        SKILL_TARGET_PATH="$SKILLS_TARGET/$SKILL_NAME"
        if [ ! -L "$SKILL_TARGET_PATH" ] && [ ! -e "$SKILL_TARGET_PATH" ]; then
            REL_SKILL="${SKILL_DIR#"$INSTALL_DIR"/}"
            REL_SKILL="${REL_SKILL%/}"
            ln -s "../../.dev-team-agents/${REL_SKILL}" "$SKILL_TARGET_PATH"
        fi
    done
done
echo "→ Skills linked: .claude/skills/"

# Prune stale skill symlinks left over from renamed or removed skills.
# Only removes symlinks that point into dev-team-agents — user-owned skills are untouched.
_stale_count=0
for _SKILL_LINK in "$SKILLS_TARGET"/*; do
    [ -L "$_SKILL_LINK" ] || continue
    case "$(readlink "$_SKILL_LINK")" in
        *dev-team-agents/*) ;;
        *) continue ;;
    esac
    if [ ! -e "$_SKILL_LINK" ]; then
        rm -f "$_SKILL_LINK"
        _stale_count=$((_stale_count + 1))
    fi
done
[ "$_stale_count" -gt 0 ] && echo "→ Removed $_stale_count stale skill symlink(s)"

# ── Step 6: Link commands ─────────────────────────────────────────
# Commands are grouped under .claude/commands/devteam/ so they are invoked
# as /devteam:plan, /devteam:backend, etc. — namespaced and separate from
# any project-specific commands at the .claude/commands/ root.
COMMANDS_LINK="$COMMANDS_TARGET/devteam"
if [ ! -L "$COMMANDS_LINK" ] && [ ! -e "$COMMANDS_LINK" ]; then
    ln -s "../../.dev-team-agents/commands" "$COMMANDS_LINK"
    echo "→ Commands linked: .claude/commands/devteam/ (invoke as /devteam:plan, /devteam:backend, etc.)"
else
    echo "→ Commands already linked: .claude/commands/devteam/ (skipped)"
fi

# ── Step 6b: Verify symlinks materialized as real links ──────────
# On Windows without Developer Mode / core.symlinks=true, `ln -s` and git
# checkout write the link target into a plain text file instead of a real
# symlink. git-bash's `ls -la` still shows it as lrwxrwxrwx (MSYS emulation),
# but Claude Code sees a file — so the dev-team silently disappears. Detect
# it here so the install does not report false success.
_is_materialized() { [ -e "$1" ] && [ ! -L "$1" ] && [ ! -d "$1" ]; }
_broken_links=0
_is_materialized "$AGENTS_LINK"   && _broken_links=$((_broken_links + 1))
_is_materialized "$COMMANDS_LINK" && _broken_links=$((_broken_links + 1))
for _sl in "$SKILLS_TARGET"/*; do
    [ -e "$_sl" ] || continue
    _is_materialized "$_sl" && _broken_links=$((_broken_links + 1))
done

if [ "$_broken_links" -gt 0 ]; then
    echo ""
    echo "⚠️  ${_broken_links} link(s) were written as plain files, not symlinks."
    echo "    This machine cannot create native symlinks (typical on Windows"
    echo "    without Developer Mode). The dev-team will NOT load until this is"
    echo "    fixed. Repair options, in order of preference:"
    echo ""
    echo "    1. Enable Developer Mode (recommended, no admin):"
    echo "       Settings → System → For developers → 'Developer Mode' ON,"
    echo "       then re-run this installer."
    echo "    2. Run once in an elevated (Administrator) terminal:"
    echo "       git config core.symlinks true && git checkout -- .claude"
    echo "    3. After first install, run the repair helper anytime:"
    echo "       bash .dev-team-agents/scripts/fix-symlinks.sh"
    echo ""
    echo "    Restart Claude Code after repairing so it re-indexes the dev-team."
    echo ""
fi

# ── Step 7: Configure hooks in .claude/settings.json ────────────
# Hooks are wrapped with `env -u BASH_ENV -u ENV` so that WSL environments
# where BASH_ENV=/etc/bash.bashrc do not trigger bashrc errors on every hook
# invocation (start-systemd-namespace is absent in many WSL setups).
# The command finds the project root first: Claude Code runs a hook in the session's CURRENT
# directory, which a Bash `cd` moves, and a relative path from a subdirectory names nothing. It
# walks up to the nearest directory holding the hooks (or the `core-dir` pointer, when the
# scripts link is gone: then it runs `self-heal.sh` from the store), then falls back to
# $CLAUDE_PROJECT_DIR. A linked worktree is swapped for the main checkout when that has hooks too.
# `_HOOK_TEMPLATE` is that command with `@SCRIPT@` for the script name.
# Same command as `scripts/lib/devteam/hooks.py:command_for` — keep the two equal.
# shellcheck disable=SC2016 # the $ are literal here: the hook's own bash -c expands them
_HOOK_TEMPLATE='env -u BASH_ENV -u ENV bash -c '"'"'for d in "$PWD" "$(pwd -P)"; do while [ -n "$d" ] && [ ! -d "$d/.dev-team-agents/scripts/hooks" ] && [ ! -f "$d/.dev-team-agents/core-dir" ]; do p=${d%/*}; [ "$p" = "$d" ] && p=; d=$p; done; [ -n "$d" ] && break; done; r=${CLAUDE_PROJECT_DIR:-}; if [ -n "$d" ] && [ -n "$r" ]; then v=$(unset GIT_DIR GIT_COMMON_DIR GIT_WORK_TREE GIT_INDEX_FILE; dp=$(cd "$d" && pwd -P) && rp=$(cd "$r" && pwd -P) || exit; case "$rp/" in ("$dp"/*) echo ok; exit;; esac; case "$dp" in ("$rp"/*) ;; (*) exit;; esac; a=$(cd "$d" && x=$(git rev-parse --absolute-git-dir 2>/dev/null) && cd "$x" && pwd -P) || exit; t=$(cd "$d" && git rev-parse --show-toplevel 2>/dev/null) || exit; g=$(cd "$r" && x=$(git rev-parse --absolute-git-dir 2>/dev/null) && cd "$x" && pwd -P) || exit; c=$(cd "$r" && x=$(git rev-parse --git-common-dir 2>/dev/null) && cd "$x" && pwd -P) || exit; if [ "$a" = "$g" ]; then w=$(cd "$r" && git rev-parse --show-toplevel 2>/dev/null) || exit; else case "$a" in ("$c"/worktrees/*) b=$(cat "$a/gitdir") && w=$(cd "${b%/.git}" && pwd -P) || exit;; (*) exit;; esac; fi; [ -n "$w" ] && [ "$t" = "$w" ] || exit; [ "$dp" = "$w" ] || ! git -C "$w" check-ignore -q "$dp" || exit; echo ok); [ "$v" = ok ] || { echo "dev-team-agents: ignored the hooks in $d (not part of this project); running the project ones" >&2; d=; }; fi; e=${d:-${CLAUDE_PROJECT_DIR:-.}}; s=$e; if [ -f "$e/.git" ]; then m=$(unset GIT_DIR GIT_COMMON_DIR GIT_WORK_TREE GIT_INDEX_FILE; x=$(git -C "$e" rev-parse --git-common-dir 2>/dev/null) && cd -P "$e" && cd -P "$x" && c=$(pwd -P) && cd -P .. && m=$(pwd -P) && g=$(git -C "$m" rev-parse --absolute-git-dir 2>/dev/null) && g=$(cd -P "$g" && pwd -P) && [ "$g" = "$c" ] && echo "$m"); [ -n "$m" ] && { [ -d "$m/.dev-team-agents/scripts/hooks" ] || [ -f "$m/.dev-team-agents/core-dir" ]; } && s=$m; fi; cd "$e" && { [ -d "$s/.dev-team-agents/scripts/hooks" ] || [ ! -f "$s/.dev-team-agents/core-dir" ] || { c=$(cat "$s/.dev-team-agents/core-dir") && exec bash "$c/versions/$(cat "$c/current")/scripts/hooks/lib/self-heal.sh" @SCRIPT@ "$s"; }; exec bash "$s/.dev-team-agents/scripts/hooks/@SCRIPT@"; }'"'"''
_hook_cmd() {
    printf '%s' "${_HOOK_TEMPLATE//@SCRIPT@/$1}"
}
# The same command as a JSON string body, for the settings.json written from a heredoc.
_json_str() {
    printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g'
}
PRE_TOOL_USE_HOOK="$(_hook_cmd pre-tool-use.sh)"
STOP_HOOK="$(_hook_cmd stop.sh)"
SESSION_START_HOOK="$(_hook_cmd session-start.sh)"
PRE_COMPACT_HOOK="$(_hook_cmd pre-compact.sh)"
POST_TOOL_USE_HOOK="$(_hook_cmd post-tool-use.sh)"
SESSION_END_HOOK="$(_hook_cmd session-end.sh)"
USER_PROMPT_HOOK="$(_hook_cmd user-prompt-submit.sh)"
SUBAGENT_SUPERVISE_HOOK="$(_hook_cmd subagent-supervise.sh)"
SESSION_WAITING_HOOK="$(_hook_cmd session-waiting.sh)"

if [ ! -f "$SETTINGS_FILE" ]; then
    cat > "$SETTINGS_FILE" <<EOF
{
  "includeCoAuthoredBy": false,
  "hooks": {
    "PreToolUse": [
      {
        "matcher": ".*",
        "hooks": [
          {
            "type": "command",
            "command": "$(_json_str "$PRE_TOOL_USE_HOOK")"
          }
        ]
      }
    ],
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "$(_json_str "$STOP_HOOK")"
          }
        ]
      }
    ],
    "SessionStart": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "$(_json_str "$SESSION_START_HOOK")"
          }
        ]
      }
    ],
    "PreCompact": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "$(_json_str "$PRE_COMPACT_HOOK")"
          }
        ]
      }
    ],
    "PostToolUse": [
      {
        "matcher": "TodoWrite|TaskCreate|TaskUpdate|Agent|Task|Bash|PowerShell|Edit|MultiEdit|Write|NotebookEdit|mcp__.*create_pull_request|mcp__.*merge_pull_request|AskUserQuestion",
        "hooks": [
          {
            "type": "command",
            "command": "$(_json_str "$POST_TOOL_USE_HOOK")"
          }
        ]
      }
    ],
    "PostToolUseFailure": [
      {
        "matcher": "Agent|Task|Bash|PowerShell|mcp__.*create_pull_request",
        "hooks": [
          {
            "type": "command",
            "command": "$(_json_str "$POST_TOOL_USE_HOOK")"
          }
        ]
      }
    ],
    "SessionEnd": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "$(_json_str "$SESSION_END_HOOK")"
          }
        ]
      }
    ],
    "UserPromptSubmit": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "$(_json_str "$USER_PROMPT_HOOK")"
          }
        ]
      }
    ],
    "SubagentStop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "$(_json_str "$SUBAGENT_SUPERVISE_HOOK")"
          }
        ]
      }
    ],
    "Notification": [
      {
        "matcher": "permission_prompt",
        "hooks": [
          {
            "type": "command",
            "command": "$(_json_str "$SESSION_WAITING_HOOK")"
          }
        ]
      }
    ]
  }
}
EOF
    echo "→ Created .claude/settings.json with hook dispatchers"
else
    # Inject missing hooks into existing settings.json via python3 (safe JSON merge)
    _inject_hook() {
        local hook_type="$1"
        local hook_cmd="$2"
        local check_str="$3"

        if grep -q "$check_str" "$SETTINGS_FILE" 2>/dev/null; then
            if [ "$hook_type" = "PostToolUse" ] && command -v python3 >/dev/null 2>&1; then
                # An entry written before review capture only matched the todo tools. Only OUR
                # entry, and only when its matcher is exactly a value we shipped before, is
                # widened; anything else is the user's own choice and is left alone.
                python3 - "$SETTINGS_FILE" "$check_str" <<'PYEOF'
import sys, json

settings_file, check_str = sys.argv[1], sys.argv[2]
with open(settings_file, 'r') as f:
    data = json.load(f)
wanted = "TodoWrite|TaskCreate|TaskUpdate|Agent|Task|Bash|PowerShell|Edit|MultiEdit|Write|NotebookEdit|mcp__.*create_pull_request|mcp__.*merge_pull_request|AskUserQuestion"
previous = ("TodoWrite|TaskCreate|TaskUpdate", "TodoWrite|TaskCreate|TaskUpdate|Agent|Task", "TodoWrite|TaskCreate|TaskUpdate|Agent|Task|Bash|mcp__.*create_pull_request|mcp__.*merge_pull_request", "TodoWrite|TaskCreate|TaskUpdate|Agent|Task|Bash|Edit|MultiEdit|Write|NotebookEdit|mcp__.*create_pull_request|mcp__.*merge_pull_request", "TodoWrite|TaskCreate|TaskUpdate|Agent|Task|Bash|Edit|MultiEdit|Write|NotebookEdit|mcp__.*create_pull_request|mcp__.*merge_pull_request|AskUserQuestion")
changed = False
for entry in data.get('hooks', {}).get('PostToolUse', []):
    if not isinstance(entry, dict):
        continue
    commands = [h.get('command', '') for h in entry.get('hooks', []) if isinstance(h, dict)]
    if not any(check_str in c for c in commands) or entry.get('matcher') == wanted:
        continue
    if entry.get('matcher') in previous:
        entry['matcher'] = wanted
        changed = True
    else:
        print("→ NOTE: PostToolUse matcher %r is not one dev-team-agents shipped, so it was left as is; the task board (reviews, PR/MR Created) needs it to be %r" % (entry.get('matcher'), wanted), file=sys.stderr)
if changed:
    with open(settings_file, 'w') as f:
        json.dump(data, f, indent=2)
        f.write('\n')
PYEOF
            fi
            echo "→ $hook_type hook already present in .claude/settings.json"
            return
        fi

        if command -v python3 >/dev/null 2>&1; then
            python3 - "$SETTINGS_FILE" "$hook_type" "$hook_cmd" <<'PYEOF'
import sys, json

settings_file, hook_type, hook_cmd = sys.argv[1], sys.argv[2], sys.argv[3]

with open(settings_file, 'r') as f:
    data = json.load(f)

hooks = data.setdefault('hooks', {})
entries = hooks.setdefault(hook_type, [])

new_entry = {"hooks": [{"type": "command", "command": hook_cmd}]}
if hook_type == "PreToolUse":
    new_entry["matcher"] = ".*"
elif hook_type == "PostToolUse":
    new_entry["matcher"] = "TodoWrite|TaskCreate|TaskUpdate|Agent|Task|Bash|PowerShell|Edit|MultiEdit|Write|NotebookEdit|mcp__.*create_pull_request|mcp__.*merge_pull_request|AskUserQuestion"
elif hook_type == "Notification":
    new_entry["matcher"] = "permission_prompt"

entries.append(new_entry)

with open(settings_file, 'w') as f:
    json.dump(data, f, indent=2)
    f.write('\n')
PYEOF
            echo "→ Added $hook_type hook to .claude/settings.json"
        else
            echo "→ NOTE: python3 not found. Add this $hook_type hook manually to $SETTINGS_FILE:"
            echo "  { \"type\": \"command\", \"command\": \"$hook_cmd\" }"
        fi
    }

    # Migrate existing hook commands to use `env -u BASH_ENV -u ENV` wrapper
    # (fixes WSL /etc/bash.bashrc noise from start-systemd-namespace).
    if grep -q "hooks/pre-tool-use.sh\|hooks/stop.sh\|hooks/session-start.sh\|hooks/pre-compact.sh\|hooks/post-tool-use.sh\|hooks/session-end.sh\|hooks/user-prompt-submit.sh" "$SETTINGS_FILE" 2>/dev/null; then
        if ! grep -q "env -u BASH_ENV" "$SETTINGS_FILE" 2>/dev/null; then
            if command -v python3 >/dev/null 2>&1; then
                python3 - "$SETTINGS_FILE" <<'PYEOF'
import sys, json, re

settings_file = sys.argv[1]
with open(settings_file, 'r') as f:
    content = f.read()

# Replace bare hook paths with env-wrapped versions
hooks = ["pre-tool-use.sh", "stop.sh", "session-start.sh", "pre-compact.sh", "post-tool-use.sh", "session-end.sh", "user-prompt-submit.sh"]
for hook in hooks:
    pattern = r'(\.dev-team-agents/scripts/hooks/' + re.escape(hook) + r')'
    replacement = r'env -u BASH_ENV -u ENV \1'
    content = re.sub(pattern, replacement, content)

with open(settings_file, 'w') as f:
    f.write(content)
PYEOF
                echo "→ Migrated hook commands to use env -u BASH_ENV (WSL fix)"
            fi
        else
            echo "→ Hook commands already use env -u BASH_ENV (skipped)"
        fi
    fi

    _inject_hook "PreToolUse"   "$PRE_TOOL_USE_HOOK"   "hooks/pre-tool-use.sh"
    _inject_hook "Stop"         "$STOP_HOOK"           "hooks/stop.sh"
    _inject_hook "SessionStart" "$SESSION_START_HOOK"  "hooks/session-start.sh"
    _inject_hook "PreCompact"   "$PRE_COMPACT_HOOK"    "hooks/pre-compact.sh"
    _inject_hook "PostToolUse"  "$POST_TOOL_USE_HOOK"  "hooks/post-tool-use.sh"
    _inject_hook "SessionEnd"   "$SESSION_END_HOOK"    "hooks/session-end.sh"
    _inject_hook "UserPromptSubmit" "$USER_PROMPT_HOOK" "hooks/user-prompt-submit.sh"
    _inject_hook "SubagentStop" "$SUBAGENT_SUPERVISE_HOOK" "hooks/subagent-supervise.sh"
    _inject_hook "Notification" "$SESSION_WAITING_HOOK" "hooks/session-waiting.sh"

    # An entry written before the command found the project root runs from whatever directory
    # the session is in, and one written before ADR-0043 runs a nested checkout's hooks. Rewrite an
    # entry whose command is EXACTLY one we shipped to the current one, in place; a user's own wrapper around our script, and the matcher on ours, are kept.
    if command -v python3 >/dev/null 2>&1; then
        python3 - "$SETTINGS_FILE" \
            "pre-tool-use.sh=$PRE_TOOL_USE_HOOK" "stop.sh=$STOP_HOOK" \
            "session-start.sh=$SESSION_START_HOOK" "pre-compact.sh=$PRE_COMPACT_HOOK" \
            "post-tool-use.sh=$POST_TOOL_USE_HOOK" "session-end.sh=$SESSION_END_HOOK" \
            "user-prompt-submit.sh=$USER_PROMPT_HOOK" "subagent-supervise.sh=$SUBAGENT_SUPERVISE_HOOK" \
            "session-waiting.sh=$SESSION_WAITING_HOOK" <<'PYEOF'
import sys, json

settings_file = sys.argv[1]
wanted = dict(arg.split("=", 1) for arg in sys.argv[2:])
with open(settings_file, 'r') as f:
    data = json.load(f)
changed = False
for entries in (data.get('hooks') or {}).values():
    if not isinstance(entries, list):
        continue
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        for hook in entry.get('hooks') or []:
            if not isinstance(hook, dict):
                continue
            command = hook.get('command') or ''
            for script, current in wanted.items():
                path = ".dev-team-agents/scripts/hooks/" + script
                # A root-walk command an earlier release wrote (before the nested-checkout guard,
                # ADR-0043) is ours too: same opening, same closing `exec` of this script.
                walk = command.startswith("env -u BASH_ENV -u ENV bash -c 'for d in \"$PWD\"") and \
                    (command.endswith("exec bash " + path + "; }'") or command.endswith('exec bash "$s/' + path + '"; }\''))
                if command != current and (command in (path, "env -u BASH_ENV -u ENV " + path) or walk):
                    hook['command'] = current
                    changed = True
if changed:
    with open(settings_file, 'w') as f:
        json.dump(data, f, indent=2)
        f.write('\n')
    print("→ Hook commands now run from the project root")
PYEOF
    fi

    # A failed subagent launch never reaches PostToolUse: the same dispatcher retires it.
    if command -v python3 >/dev/null 2>&1; then
        python3 - "$SETTINGS_FILE" "$POST_TOOL_USE_HOOK" <<'PYEOF'
import sys, json

settings_file, hook_cmd = sys.argv[1], sys.argv[2]
with open(settings_file, 'r') as f:
    data = json.load(f)
entries = data.setdefault('hooks', {}).setdefault('PostToolUseFailure', [])
ours = [
    e for e in entries
    if isinstance(e, dict) and any(
        "hooks/post-tool-use.sh" in h.get('command', '') for h in e.get('hooks', []) if isinstance(h, dict)
    )
]
wanted = "Agent|Task|Bash|PowerShell|mcp__.*create_pull_request"
changed = False
if not ours:
    entries.append({"matcher": wanted, "hooks": [{"type": "command", "command": hook_cmd}]})
    changed = True
else:
    # Only our entry, and only a matcher we shipped before, is widened (a PR/MR "already exists"
    # result arrives as a failed Bash call); a matcher the user chose is left alone.
    for entry in ours:
        if entry.get('matcher') in ("Agent|Task", "Agent|Task|Bash|mcp__.*create_pull_request"):
            entry['matcher'] = wanted
            changed = True
if changed:
    with open(settings_file, 'w') as f:
        json.dump(data, f, indent=2)
        f.write('\n')
PYEOF
    fi

    # Ensure includeCoAuthoredBy is set to false (idempotent)
    if ! grep -q '"includeCoAuthoredBy"' "$SETTINGS_FILE" 2>/dev/null; then
        if command -v python3 >/dev/null 2>&1; then
            python3 - "$SETTINGS_FILE" <<'PYEOF'
import sys, json

settings_file = sys.argv[1]
with open(settings_file, 'r') as f:
    data = json.load(f)

data['includeCoAuthoredBy'] = False

with open(settings_file, 'w') as f:
    json.dump(data, f, indent=2)
    f.write('\n')
PYEOF
            echo "→ Set includeCoAuthoredBy: false in .claude/settings.json"
        else
            echo "→ NOTE: python3 not found. Add manually to $SETTINGS_FILE: \"includeCoAuthoredBy\": false"
        fi
    fi
fi

# ── Step 7b: Ask rules for writes through `devteam integration call` (ADR-0032) ──
# The same rules `devteam bind` merges through scripts/lib/devteam/hooks.py: a write to an
# integration's API prompts the user in Claude Code's own dialog, which the agent cannot
# answer itself. Only our entries are added; a file that is not strict JSON is left alone.
if command -v python3 >/dev/null 2>&1 && [ -f "$INSTALL_DIR/scripts/lib/permission_rules.py" ]; then
    if python3 "$INSTALL_DIR/scripts/lib/permission_rules.py" claude "$SETTINGS_FILE"; then
        echo "→ Integration-write ask rules present in .claude/settings.json"
    else
        echo "→ NOTE: the integration-write ask rules were not added to $SETTINGS_FILE (see above)."
    fi
fi

# ── Step 7c: orchestrator_default (ADR-0062) ─────────────────────────────────
# Personal, so the key goes to .claude/settings.local.json, never the committed settings.json:
# written only when absent, removed only while it holds "orchestrator". The same rule
# `devteam bind` applies through scripts/lib/devteam/default_agent.py. opencode and Codex have none.
if command -v python3 >/dev/null 2>&1 && [ -f "$INSTALL_DIR/scripts/lib/default_agent.py" ]; then
    if ! python3 "$INSTALL_DIR/scripts/lib/default_agent.py" claude "$PROJECT_ROOT"; then
        echo "→ NOTE: orchestrator_default was not applied to .claude/settings.local.json (see above)."
    fi
fi

# ── Step 8: Install the canonical pre-compact checkpoint rule in CLAUDE.md ──
_TARGET_CLAUDE_MD="$PROJECT_ROOT/CLAUDE.md"
_DTA_MARKER="<!-- dev-team-agents: pre-compact-auto-summary -->"
_DTA_COMPACT_TEMPLATE="$INSTALL_DIR/templates/instruction-blocks/pre-compact-auto-summary.md"

if [ ! -f "$_DTA_COMPACT_TEMPLATE" ]; then
    echo "→ NOTE: canonical pre-compact checkpoint template is unavailable (skipped)." >&2
elif command -v python3 >/dev/null 2>&1; then
    _DTA_COMPACT_RESULT="$(python3 - "$INSTALL_DIR/scripts/lib" "$PROJECT_ROOT" "$_TARGET_CLAUDE_MD" "$_DTA_COMPACT_TEMPLATE" <<'PYEOF'
import sys
sys.path[:] = [entry for entry in sys.path if entry]
sys.path.insert(0, sys.argv[1])
from devteam.instruction_setup import sync_compact_rule

print(sync_compact_rule(sys.argv[2], sys.argv[3], sys.argv[4]))
PYEOF
)"
    case "$_DTA_COMPACT_RESULT" in
        inserted) echo "→ Injected pre-compact session checkpoint rule into CLAUDE.md" ;;
        migrated) echo "→ Migrated pre-compact session checkpoint rule in CLAUDE.md" ;;
        rejected|changed) echo "→ NOTE: pre-compact session checkpoint rule was not updated safely." >&2 ;;
        not-utf8) echo "→ NOTE: CLAUDE.md is not valid UTF-8; it was left as it is. Save it as UTF-8 and run the install again." >&2 ;;
        kept-legacy) echo "→ NOTE: CLAUDE.md keeps an edited legacy pre-compact rule; it was not replaced. Merge the current text from .dev-team-agents/templates/instruction-blocks/pre-compact-auto-summary.md by hand." >&2 ;;
        *) echo "→ Pre-compact session checkpoint rule already present in CLAUDE.md (preserved)" ;;
    esac
else
    echo "→ NOTE: Python is required to update the pre-compact session checkpoint rule safely (skipped)." >&2
fi

# ── Step 8b: Inject Commit Rule into project CLAUDE.md ───────────────────────
# Without this, the Work Summary Table + skill-load + no-attribution rules
# from the framework's own CLAUDE.md only apply to /devteam:commit (wired
# directly into commands/commit.md, which IS shipped) — a direct-prompt
# commit ("commit this") in an installed project has no shipped file telling
# it to load conventional-commits or show the table. This mirrors Step 8's
# injection mechanism exactly (same marker-guarded append, same file).
_DTA_COMMIT_MARKER="<!-- dev-team-agents: commit-rule -->"

# Prints valid, not-utf8 or unchecked. Asked of the file itself and not taken from Step 8, which does
# not decode a symlink and does not run without the template or Python. `-f` follows a link, as the
# append does.
_dta_utf8_state() {
    local _rc=0
    if [ ! -f "$1" ]; then echo valid; return; fi
    if [ ! -r "$1" ]; then echo unchecked; return; fi
    if command -v python3 >/dev/null 2>&1; then
        python3 -c 'import sys
try:
    sys.stdin.buffer.read().decode("utf-8")
except UnicodeDecodeError:
    sys.exit(3)' < "$1" 2>/dev/null || _rc=$?
        case "$_rc" in
            0) echo valid; return ;;
            3) echo not-utf8; return ;;
        esac
    fi
    if command -v iconv >/dev/null 2>&1; then
        if iconv -f UTF-8 -t UTF-8 < "$1" >/dev/null 2>&1; then echo valid; else echo not-utf8; fi
        return
    fi
    echo unchecked
}
# Appends stdin to $1 in that file's line ending (CRLF when most of its lines end so, else LF),
# leaving every byte already there as it is. The last line appended is always terminated.
_dta_append_block() {
    local _line="" _crlf=0 _total=0 _eol=$'\n' _open=""
    if [ -f "$1" ]; then
        while IFS= read -r _line; do
            _total=$((_total + 1))
            case "$_line" in *$'\r') _crlf=$((_crlf + 1)) ;; esac
        done < "$1"
        if [ -n "$_line" ]; then _open=1; fi
    fi
    if [ $((_crlf * 2)) -gt "$_total" ]; then _eol=$'\r\n'; fi
    {
        if [ -n "$_open" ]; then printf '%s' "$_eol"; fi
        while IFS= read -r _line; do
            printf '%s%s' "$_line" "$_eol"
        done
    } >> "$1"
}
_DTA_CLAUDE_MD_STATE="$(_dta_utf8_state "$_TARGET_CLAUDE_MD")"

if [ "$_DTA_CLAUDE_MD_STATE" = "not-utf8" ]; then
    echo "→ Commit rule not added: CLAUDE.md is not valid UTF-8; it was left as it is." >&2
elif [ "$_DTA_CLAUDE_MD_STATE" = "unchecked" ]; then
    echo "→ Commit rule not added: CLAUDE.md could not be checked for UTF-8; it was left as it is." >&2
elif ! grep -qF "$_DTA_COMMIT_MARKER" "$_TARGET_CLAUDE_MD" 2>/dev/null; then
    _dta_append_block "$_TARGET_CLAUDE_MD" <<'CLAUDEEOF'

<!-- dev-team-agents: commit-rule -->
## Commit Rule (dev-team-agents)
When making a git commit for any task — whether triggered by `/devteam:commit` or a direct prompt request — apply these rules:

1. Load `.dev-team-agents/skills/shared/conventional-commits/SKILL.md` before writing the commit message
2. Defer to the project's own pattern first: run `git log --oneline -10` and check whether the existing history follows Conventional Commits or a different format (e.g., GitHub-style `[feature]`, plain imperative, Jira ticket prefix). If a project-specific pattern is clearly in use, follow it instead
3. Never include AI attribution: no `Co-Authored-By: Claude`, no `🤖 Generated with Claude Code`, no AI tooling references in commit messages, PR titles, or PR bodies
4. Show the **Work Summary Table** from the loaded skill's § Work Summary Table before presenting the commit plan — whether the commit is planned or executed directly
CLAUDEEOF
    echo "→ Injected commit rule into CLAUDE.md"
else
    echo "→ Commit rule already present in CLAUDE.md (skipped)"
fi

# ── Step 9: Record installed version ─────────────────────────────
mkdir -p "$USER_DATA_DIR"
state_set installed_version "$RESOLVED" "$USER_DATA_DIR/state.json"
if [ -n "$PREV_CHECK" ]; then
    state_set last_update_check "$PREV_CHECK" "$USER_DATA_DIR/state.json"
else
    state_set last_update_check "$(date +%s)" "$USER_DATA_DIR/state.json"
fi

# ── Step 10: Ensure user-data dir and worktree session are gitignored ────────
_GITIGNORE="$PROJECT_ROOT/.gitignore"

# Remove legacy individual entries if present (migration to directory pattern).
# state.json needs no entry of its own — the directory-level pattern below
# already covers everything under user-data/ except the graphify.json exception (a file kept from the retired Graphify plugin).
_LEGACY_ENTRIES=(
    ".dev-team-agents/user-data/session-summary.md"
    ".dev-team-agents/user-data/.last-update-check"
    ".dev-team-agents/user-data/.installed-version"
    ".dev-team-agents/user-data/.auto-update"
)
if [ -f "$_GITIGNORE" ]; then
    for _LEGACY in "${_LEGACY_ENTRIES[@]}"; do
        # Use a temp file to remove the line in-place (portable, no sed -i -e portability issues)
        if grep -vF "$_LEGACY" "$_GITIGNORE" > "$_GITIGNORE.tmp"; then
            mv "$_GITIGNORE.tmp" "$_GITIGNORE"
        fi
    done
fi

# Add directory-level ignore (covers all user-data files at once)
_add_gitignore() {
    local _entry="$1"
    if [ -f "$_GITIGNORE" ]; then
        grep -qF "$_entry" "$_GITIGNORE" || echo "$_entry" >> "$_GITIGNORE"
    else
        echo "$_entry" >> "$_GITIGNORE"
    fi
}

_add_gitignore ".dev-team-agents/user-data/"
_add_gitignore "!.dev-team-agents/user-data/graphify.json"
_add_gitignore ".dev-team-agents/user-data/credentials.local.json"
_add_gitignore ".dev-team-agents/credentials.local.json"
_add_gitignore ".codegraph/"
_add_gitignore ".dev-team-agents/credentials.local.json.*"
_add_gitignore ".dev-team-agents/.worktree-session"
_add_gitignore ".dev-team-agents/.learn-last-run"
# Where install-opencode.sh / install-codex.sh --adopt move the files they replace.
_add_gitignore ".dev-team-agents/quarantine/"
_add_gitignore ".worktrees/"
# A workflow command's working files, removed by the engine after each step.
_add_gitignore "/.devteam-tmp/"

echo "→ .gitignore updated (user-data dir pattern + credentials + worktree-session + learn-last-run + worktrees dir)"

# ── Step 10a: Relocate credentials.local.json to the .dev-team-agents root ──
# ADR-0024: install never creates or rewrites this file; the user owns it.
# Move only when the destination is absent (never clobber, never delete), never
# through a symlink, and only after the .gitignore lines above cover the target.
_CRED_NEW="$PROJECT_ROOT/.dev-team-agents/credentials.local.json"
for _CRED_OLD in "$USER_DATA_DIR/credentials.local.json" "$PROJECT_ROOT/credentials.local.json"; do
    [ -f "$_CRED_OLD" ] && [ ! -L "$_CRED_OLD" ] || continue
    if [ ! -e "$_CRED_NEW" ] && [ ! -L "$_CRED_NEW" ]; then
        mv "$_CRED_OLD" "$_CRED_NEW"
        chmod 600 "$_CRED_NEW"
        echo "→ Moved credentials.local.json to $_CRED_NEW"
    else
        echo "→ WARNING: credentials.local.json exists at both $_CRED_OLD and $_CRED_NEW; both kept — run 'devteam doctor'"
    fi
done

# ── Step 10b: Ensure project .gitattributes enforces LF for shell scripts ─────
# Prevents Windows Git (core.autocrlf=true) from converting hook scripts to
# CRLF on clone/checkout, which causes `bash\r: No such file or directory`
# errors on WSL/Linux.
_GITATTRIBUTES="$PROJECT_ROOT/.gitattributes"

_add_gitattributes() {
    local _entry="$1"
    if [ -f "$_GITATTRIBUTES" ]; then
        grep -qF "$_entry" "$_GITATTRIBUTES" || echo "$_entry" >> "$_GITATTRIBUTES"
    else
        echo "$_entry" >> "$_GITATTRIBUTES"
    fi
}

_added_gitattributes=false

# Add catch-all rule only if no wildcard text=auto line exists yet
if ! grep -qF "* text=auto" "$_GITATTRIBUTES" 2>/dev/null; then
    _add_gitattributes "* text=auto eol=lf"
    _added_gitattributes=true
fi

# Always ensure *.sh has an explicit LF rule
if ! grep -qE '^\*\.sh[[:space:]]' "$_GITATTRIBUTES" 2>/dev/null; then
    _add_gitattributes "*.sh text eol=lf"
    _added_gitattributes=true
fi

if [ "$_added_gitattributes" = true ]; then
    echo "→ .gitattributes updated (LF enforcement for shell scripts)"
else
    echo "→ .gitattributes already has LF enforcement (skipped)"
fi

# ── Step 11: Make scripts executable ─────────────────────────────
# Walk the whole scripts/ tree instead of enumerating directories one by one.
# The manual list silently went stale when scripts/hooks/lib/, scripts/helpers/
# and scripts/lib/ were added — a recursive find cannot drift that way.
if [ -d "$INSTALL_DIR/scripts" ]; then
    find "$INSTALL_DIR/scripts" -type f -name '*.sh' -exec chmod +x {} + 2>/dev/null || true
fi

# ── Step 12: Set up user preferences ─────────────────────────────
PREFS_FILE="$USER_DATA_DIR/preferences.json"
# Keep this in sync with "language" in scripts/lib/preferences-defaults.json.
PREFS_LANGUAGE="pt-BR"
# Canonical default schema — single source of truth, also read by the
# session-start health-check backfill (scripts/hooks/session-start.sh).
PREFS_DEFAULTS_FILE="$INSTALL_DIR/scripts/lib/preferences-defaults.json"

# ── Interactivity detection ───────────────────────────────────────
# The documented install path is `curl … | bash`, where stdin is a PIPE. A
# `[ -t 0 ]` test is therefore false even when a human is sitting at the
# terminal watching the install scroll by, so it is the wrong question to ask.
# The right question is "can we reach the controlling terminal?" — which is
# exactly what reading from /dev/tty needs. Set DEVTEAM_NONINTERACTIVE=1 to
# force the silent path (CI, image builds, automated provisioning).
_can_prompt() {
    [ "${DEVTEAM_NONINTERACTIVE:-0}" = "1" ] && return 1
    [ -e /dev/tty ] || return 1
    { : </dev/tty; } 2>/dev/null || return 1
    return 0
}

# Read one line from the controlling terminal into the named variable.
# Returns non-zero on EOF or timeout, so callers can distinguish "the user
# pressed Enter" (consent to the default) from "nobody answered".
_prompt_read() {
    local __var="$1"
    local __timeout="${2:-60}"
    local __reply=""
    local __rc=0
    read -r -t "$__timeout" __reply </dev/tty || __rc=$?
    printf -v "$__var" '%s' "$__reply"
    return $__rc
}

# Ask for language preference when a terminal is reachable and
# preferences.json does not yet exist
if [ ! -f "$PREFS_FILE" ] && _can_prompt; then
    echo ""
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo " LANGUAGE PREFERENCE"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo " In which language should agents converse with you?"
    echo " (Documents and technical output always remain in English)"
    echo ""
    echo "  Examples: en  pt-BR  es  fr  de  ja  zh-CN"
    printf " Language [pt-BR]: "
    _prompt_read PREFS_LANGUAGE 60 || echo ""
    # Sanitize: this value is interpolated into JSON on the no-python3 path.
    PREFS_LANGUAGE=$(printf '%s' "$PREFS_LANGUAGE" | tr -cd 'A-Za-z0-9_-' | cut -c1-16)
    [ -n "$PREFS_LANGUAGE" ] || PREFS_LANGUAGE="pt-BR"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
elif [ ! -f "$PREFS_FILE" ]; then
    echo "→ NOTE: No terminal available. Setting language to 'pt-BR'. Edit .dev-team-agents/user-data/preferences.json to change."
fi

# Value written to a FRESH preferences.json — it comes from the canonical
# schema (auto_update: true). It is never applied to an install that already
# has a preferences.json: existing values win, and a pre-existing file that
# predates the field is treated as "never opted in" (see CONSENT_KEYS below).
AUTO_UPDATE_VALUE="true"

# The legacy .auto-update flag file predates the auto_update field. An install
# carrying it opted in explicitly, so the consent guard must not read its
# missing auto_update key as a "no" and silently revoke that choice.
LEGACY_AUTO_UPDATE="false"
if [ -f "$USER_DATA_DIR/.auto-update" ]; then
    LEGACY_AUTO_UPDATE="true"
fi

# ── Telemetry consent ─────────────────────────────────────────────
# Telemetry is only ever enabled when the user was actually given the chance
# to decline it. The default is DISABLED: if no terminal is reachable there
# is no way to obtain consent, so nothing is collected. (Previously the value
# was preset to "true" and the prompt was gated on `[ -t 0 ]`, which is false
# under the documented `curl … | bash` install — telemetry was therefore
# enabled on that path without the prompt ever being shown.)
TELEMETRY_VALUE="false"
IS_FIRST_INSTALL=false
[ ! -f "$PREFS_FILE" ] && IS_FIRST_INSTALL=true

if [ "$IS_FIRST_INSTALL" = true ] && _can_prompt; then
    echo ""
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo " ANONYMOUS USAGE TELEMETRY"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo " dev-team-agents collects anonymous usage data to help us"
    echo " understand which agents and commands are most useful."
    echo ""
    echo " What is collected: agent/command names, install events,"
    echo " session counts. No code, file paths, or personal data."
    echo " Full details: PRIVACY.md in the installed package."
    echo ""
    echo " You can opt out at any time by setting"
    echo "   \"telemetry\": false  in .dev-team-agents/user-data/preferences.json"
    echo ""
    printf " Enable anonymous telemetry? [Y/n]: "
    if _prompt_read _TELEMETRY_INPUT 60; then
        case "${_TELEMETRY_INPUT:-y}" in
            [nN]*) TELEMETRY_VALUE="false" ; echo "→ Telemetry disabled." ;;
            *)     TELEMETRY_VALUE="true"  ; echo "→ Telemetry enabled (opt out anytime in preferences.json)." ;;
        esac
    else
        # Timeout or EOF — silence is not consent.
        TELEMETRY_VALUE="false"
        echo ""
        echo "→ No answer received. Telemetry left DISABLED."
    fi
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
elif [ "$IS_FIRST_INSTALL" = true ]; then
    echo "→ NOTE: No terminal available to ask about anonymous telemetry, so it is DISABLED."
    echo "  Enable it later with \"telemetry\": true in .dev-team-agents/user-data/preferences.json"
    echo "  (see PRIVACY.md for exactly what would be collected)."
fi

if command -v python3 >/dev/null 2>&1; then
    python3 - "$PREFS_FILE" "$PREFS_DEFAULTS_FILE" "$PREFS_LANGUAGE" "$AUTO_UPDATE_VALUE" "$TELEMETRY_VALUE" "$IS_FIRST_INSTALL" "$LEGACY_AUTO_UPDATE" <<'PYEOF'
import sys, json, os

prefs_file, defaults_file, language, auto_update_str, telemetry_str, is_first_str, \
    legacy_auto_update_str = sys.argv[1:8]
auto_update = (auto_update_str == "true")
telemetry = (telemetry_str == "true")
is_first = (is_first_str == "true")
legacy_auto_update = (legacy_auto_update_str == "true")

# Load the canonical static default schema (single source of truth). If it is
# unreadable, fall back to a minimal set so the install still produces a file;
# the session-start backfill will complete any missing keys on next session.
try:
    with open(defaults_file) as f:
        defaults = json.load(f)
except (json.JSONDecodeError, IOError, FileNotFoundError):
    defaults = {}
# Overlay the prompted/dynamic values onto the static defaults
defaults["language"] = language
defaults["auto_update"] = auto_update
defaults["telemetry"] = telemetry

existing = {}
if os.path.exists(prefs_file):
    try:
        with open(prefs_file, 'r') as f:
            existing = json.load(f)
    except (json.JSONDecodeError, IOError):
        pass

# Merge: existing values win; missing keys get defaults
merged = {**defaults, **existing}
# On first install (no existing file), apply the prompted preferences
if is_first:
    merged["language"] = language
    merged["auto_update"] = auto_update
    merged["telemetry"] = telemetry
else:
    # Consent keys are opt-in and must never be switched on by a backfill.
    # An install whose preferences.json predates one of these fields never had
    # the chance to accept it, so the absent key means "no", not "use the
    # default". Only a brand-new file gets the schema's enabled default.
    for key in ("telemetry", "auto_update", "branch_overlap_active"):
        if key not in existing:
            merged[key] = False
    # …unless the legacy .auto-update flag records an explicit earlier opt-in.
    if legacy_auto_update:
        merged["auto_update"] = True

with open(prefs_file, 'w') as f:
    json.dump(merged, f, indent=2)
    f.write('\n')
PYEOF
    echo "→ User preferences: .dev-team-agents/user-data/preferences.json"
else
    # Fallback: write a plain JSON file without python3.
    # This heredoc is a hand-maintained MIRROR of
    # scripts/lib/preferences-defaults.json — there is no JSON parser on this
    # path to read the schema with. When you add or change a key there, change
    # it here too; the two drifted once already (qa_browser was missing).
    # Only ever written when no preferences.json exists, so it cannot clobber
    # a user's values and needs no consent-key guard.
    if [ ! -f "$PREFS_FILE" ]; then
        cat > "$PREFS_FILE" <<EOF
{
  "language": "$PREFS_LANGUAGE",
  "context_window_percent_warning": 55,
  "context_window_percent_limit": 65,
  "suppress_notifications": false,
  "session_summary_max_days": 30,
  "session_summary_max_entries": 30,
  "docs_stale_after_days": 30,
  "auto_update": $AUTO_UPDATE_VALUE,
  "update_check_interval_hours": 24,
  "model_max_tokens": 0,
  "session_no_commit_turns": 8,
  "telemetry": $TELEMETRY_VALUE,
  "worktree_active": false,
  "worktree_base_branch": null,
  "worktree_commit_action": "ask",
  "auto_learn_before_commit": true,
  "worktree_path": ".worktrees",
  "worktree_docker_isolate": true,
  "sprint_execution_strategy": "native-forks",
  "sprint_max_parallel": 3,
  "sprint_progress_mode": "quiet",
  "qa_browser": null,
  "review_gate_mode": "auto",
  "ci_cd_detected": null,
  "recall_active": true,
  "check_active": true,
  "repair_hints_active": true,
  "branch_overlap_active": true,
  "orchestrator_default": true
}
EOF
        echo "→ User preferences: .dev-team-agents/user-data/preferences.json"
    fi
fi

# Remove legacy .auto-update flag file (migrated to preferences.json)
if [ -f "$USER_DATA_DIR/.auto-update" ]; then
    rm -f "$USER_DATA_DIR/.auto-update"
    echo "→ Migrated .auto-update flag → preferences.json (auto_update field)"
fi

# ── Step 12b: Helper tools (ADR-0060) ────────────────────────────────────────
# `devteam bind` installs them itself; this is the same step for the standalone install.
if [ -f "$INSTALL_DIR/scripts/lib/provision-tools.sh" ]; then
    # shellcheck source=scripts/lib/provision-tools.sh
    source "$INSTALL_DIR/scripts/lib/provision-tools.sh"
    pt_provision install "$INSTALL_DIR/scripts"
fi

# ── Step 13: Send install telemetry event ────────────────────────────────────
_TELEMETRY_SEND="$INSTALL_DIR/scripts/helpers/telemetry-send.sh"
if [ -f "$_TELEMETRY_SEND" ]; then
    _INSTALL_EVENT="install"
    [ "$IS_FIRST_INSTALL" = true ] && _INSTALL_EVENT="first_install"
    bash "$_TELEMETRY_SEND" --queue "$_INSTALL_EVENT" \
        "{\"install_version\": \"$RESOLVED\"}" 2>/dev/null || true
    bash "$_TELEMETRY_SEND" --flush 2>/dev/null || true
fi

# ── Done ──────────────────────────────────────────────────────────
if [ -f "$PROJECT_ROOT/.gitignore" ] && grep -q "dev-team-agents" "$PROJECT_ROOT/.gitignore"; then
    echo ""
    echo "  NOTE: .gitignore contains 'dev-team-agents'."
    echo "  The new installer uses tarballs — no nested .git folder."
    echo "  Consider removing that entry and committing the files instead."
fi

echo ""
echo "✓ dev-team-agents $RESOLVED installed in this project"
echo ""
echo "Next steps:"
echo "  1. Run the setup-assistant:"
echo "       \"Help me set up this project with dev-team-agents\""
echo "  2. Commit the installation to your project:"
echo "       git add .claude/ && git commit -m \"chore: add dev-team-agents\""
echo "  3. To update later: .dev-team-agents/scripts/update.sh"
echo "  4. To pin a version: .dev-team-agents/scripts/update.sh v1.0.0"
echo "  5. If this project already has conventions documented in docs/ that"
echo "     were never cataloged as reuse rules, run: /devteam:sync-rules"
echo ""
echo "  Claude CLI: agents available at .claude/agents/dev-team/"
echo "  opencode:   agents registered in .opencode/opencode.json"
echo "  Codex CLI:  agents available at .codex/agents/ (run install-provider.sh codex)"
echo "  Skills:     available in your provider's skill search path"
echo ""
if [ ! -f "$PROJECT_ROOT/.dev-team-agents/plugin-settings/codegraph.json" ]; then
echo "---"
echo "Optional: CodeGraph (code graph for this codebase)"
echo ""
echo "  CodeGraph indexes your codebase so agents can query code structure"
echo "  instead of reading every file — fewer tokens per task, faster responses."
echo ""
echo "  To enable it, ask your AI CLI \"Set up CodeGraph for this project\"."
echo "  (After \`devteam bind\`, \`devteam plugin enable codegraph\` or the desktop app's"
echo "  Plugins tab do the same.)"
echo "---"
fi
