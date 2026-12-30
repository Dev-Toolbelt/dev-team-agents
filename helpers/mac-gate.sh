#!/usr/bin/env bash
# mac-gate.sh — Run what CI's macOS jobs ran, on the maintainer's Mac, against one exact commit.
# Contributor-only (never shipped). Plan: docs/development/plan-macos-off-ci.md
#
# Usage:
#   mac-gate.sh run [commit]        Run the gate (default: HEAD) and record a pass.
#   mac-gate.sh ensure <commit>     Like run, but do nothing when a valid pass exists.
#   mac-gate.sh check <commit>      Exit 0 when a valid pass exists, 1 otherwise.
#   mac-gate.sh status [commit]     Show the record and the hook.
#   mac-gate.sh install [--chain]   Install the pre-push hook (--chain keeps an existing one).
#   mac-gate.sh uninstall           Remove the hook and restore the chained one.
#
# State lives in <git common dir>/mac-gate, shared by every linked worktree. A pass is keyed by
# tree SHA and is valid only for the Python, macOS and bash versions that produced it.
# PY_JOBS (a number or "auto") overrides the Python parallelism. Nothing else alters what runs:
# the three parts are the scripts of the commit under test.
set -euo pipefail

SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
MARKER="# mac-gate managed hook"
CHAINED_NAME="pre-push.mac-gate-chained"
BASE_PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"

say() { printf 'mac-gate: %s\n' "$*"; }
die() { printf 'mac-gate: %s\n' "$*" >&2; exit 1; }
is_mac() { [ "$(uname -s)" = "Darwin" ]; }

usage() {
  sed -n '/^# Usage:/,/^#$/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' >&2
  exit 2
}

# ── Repository ──────────────────────────────────────────────────────────────

COMMON=""
STATE=""
COMMIT=""
TREE=""

open_repo() {
  local dir
  dir="$(git rev-parse --git-common-dir)" || die "not inside a git repository."
  COMMON="$(cd "$dir" && pwd -P)"
  STATE="$COMMON/mac-gate"
}

# Resolved before drop_git_env: afterwards HEAD would no longer be this worktree's.
resolve_commit() {
  COMMIT="$(git rev-parse --verify --quiet --end-of-options "${1}^{commit}")" \
    || die "not a commit: $1"
  TREE="$(git rev-parse --verify --quiet "${COMMIT}^{tree}")"
}

# git exports GIT_DIR and friends to hooks; they would redirect the clone and its checkout.
drop_git_env() {
  local var
  for var in $(git rev-parse --local-env-vars); do unset "$var"; done
}

# ── Toolchain ───────────────────────────────────────────────────────────────

NODE_WANT=""
NODE_BIN=""
PY_VERSION=""
BASH_VER=""
MAC_VERSION=""

find_node() {
  local candidate
  NODE_WANT="$(git --git-dir="$COMMON" show "${COMMIT}:app/.nvmrc" 2>/dev/null \
    | sed -e 's/#.*//' -e 's/[[:space:]]//g' -e 's/^v//' | grep -E '^[0-9]+\.[0-9]+\.[0-9]+$' | head -1 || true)"
  NODE_BIN=""
  [ -n "$NODE_WANT" ] || return 1
  candidate="$(command -v node 2>/dev/null || true)"
  if [ -n "$candidate" ] && [ "$("$candidate" --version 2>/dev/null)" = "v$NODE_WANT" ]; then
    NODE_BIN="$(cd "$(dirname "$candidate")" && pwd)"
    return 0
  fi
  candidate="${NVM_DIR:-$HOME/.nvm}/versions/node/v$NODE_WANT/bin"
  [ -x "$candidate/node" ] || return 1
  NODE_BIN="$candidate"
}

require_node() {
  [ -n "$NODE_BIN" ] && return 0
  [ -n "$NODE_WANT" ] || die "commit $COMMIT has no exact version in app/.nvmrc."
  die "node $NODE_WANT is not installed. Install it with: nvm install $NODE_WANT  (your default node is not changed)"
}

# Resolved on BASE_PATH only, never node's folder, so the versions do not depend on the shell
# that asks. The parts find the same python3 and bash.
detect_toolchain() {
  find_node || true
  PY_VERSION="$(env -i PATH="$BASE_PATH" python3 -I -c 'import platform; print(platform.python_version())')" \
    || die "python3 not found on $BASE_PATH."
  # shellcheck disable=SC2016 # expanded by the bash being asked
  BASH_VER="$(env -i PATH="$BASE_PATH" bash -c 'echo "$BASH_VERSION"')" || die "bash not found on $BASE_PATH."
  MAC_VERSION="$(sw_vers -productVersion)" || die "sw_vers failed."
}

# ── Record ──────────────────────────────────────────────────────────────────

REASON=""

field() { sed -n "s/^$2=//p" "$1" | head -1; }

pass_is_valid() {
  local record="$STATE/passes/$TREE" got
  if [ ! -f "$record" ]; then
    REASON="no recorded pass for tree $TREE"
    return 1
  fi
  got="$(field "$record" python)"
  if [ "$got" != "$PY_VERSION" ]; then
    REASON="recorded with Python $got, now $PY_VERSION"
    return 1
  fi
  got="$(field "$record" macos)"
  if [ "$got" != "$MAC_VERSION" ]; then
    REASON="recorded on macOS $got, now $MAC_VERSION"
    return 1
  fi
  got="$(field "$record" bash)"
  if [ "$got" != "$BASH_VER" ]; then
    REASON="recorded with bash $got, now $BASH_VER"
    return 1
  fi
}

write_record() {
  local tmp
  mkdir -p "$STATE/passes"
  tmp="$(mktemp "$STATE/passes/.tmp.XXXXXX")"
  printf 'tree=%s\ncommit=%s\npython=%s\nmacos=%s\nbash=%s\ndate=%s\nduration_seconds=%s\n' \
    "$TREE" "$COMMIT" "$PY_VERSION" "$MAC_VERSION" "$BASH_VER" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$1" >"$tmp"
  mv -f "$tmp" "$STATE/passes/$TREE"
}

# ── Lock ────────────────────────────────────────────────────────────────────

# flock on an inherited descriptor: the kernel drops it when the owner dies, so a crashed or
# killed gate never leaves a stale lock. The parts run with fd 9 closed.
take_lock() {
  mkdir -p "$STATE"
  exec 9>>"$STATE/lock"
  if ! env -i PATH="$BASE_PATH" python3 -I -c 'import fcntl; fcntl.flock(9, fcntl.LOCK_EX | fcntl.LOCK_NB)' 2>/dev/null; then
    say "another gate is running (pid $(cat "$STATE/lock.pid" 2>/dev/null || echo '?')); waiting for it."
    env -i PATH="$BASE_PATH" python3 -I -c 'import fcntl; fcntl.flock(9, fcntl.LOCK_EX)' \
      || die "could not take the lock."
  fi
  echo "$$" >"$STATE/lock.pid"
}

# ── Run ─────────────────────────────────────────────────────────────────────

WORK=""
LOGS=""
PIDS=""

parts_alive() {
  local pid
  for pid in $PIDS; do
    if kill -0 -- "-$pid" 2>/dev/null; then return 0; fi
  done
  return 1
}

# Nothing may still be writing when the folder is removed and the lock released.
stop_parts() {
  local pid tries=0
  for pid in $PIDS; do kill -TERM -- "-$pid" 2>/dev/null || true; done
  while parts_alive && [ "$tries" -lt 50 ]; do
    sleep 0.1
    tries=$((tries + 1))
  done
  for pid in $PIDS; do kill -KILL -- "-$pid" 2>/dev/null || true; done
  PIDS=""
}

cleanup() {
  stop_parts
  if [ -n "$WORK" ] && [ -d "$WORK" ]; then
    chmod -R u+w "$WORK" 2>/dev/null || true
    rm -rf "$WORK" 2>/dev/null || say "could not remove $WORK"
  fi
  WORK=""
}

# clean_env <name> <command…>: allowlisted environment, HOME and TMPDIR of its own.
clean_env() {
  local dir
  # Neutral names: a part's name in a path (".../python/tmp") makes the hook guards under test
  # read a command that names it as an interpreter line.
  case "$1" in
    git) dir="p0" ;;
    app) dir="p1" ;;
    python) dir="p2" ;;
    contracts) dir="p3" ;;
    *) die "unknown part: $1" ;;
  esac
  shift
  mkdir -p "$WORK/$dir/home" "$WORK/$dir/tmp"
  env -i \
    PATH="$WORK/p0/tools:$BASE_PATH" GIT_SSH_COMMAND=false HOME="$WORK/$dir/home" TMPDIR="$WORK/$dir/tmp" \
    USER="$(id -un)" LOGNAME="$(id -un)" SHELL=/bin/bash LANG=en_US.UTF-8 CI=true \
    npm_config_cache="$STATE/npm-cache" \
    "$@"
}

# start_part <name> <command…>: background job in its own process group (set -m), so an
# interrupted gate can stop everything it spawned. Sets LAST_PID.
LAST_PID=""
start_part() {
  local name="$1"
  shift
  say "running $name (log: $LOGS/$name.log)"
  set -m
  ( cd "$WORK/repo" && clean_env "$name" "$@" ) >"$LOGS/$name.log" 2>&1 </dev/null 9>&- &
  LAST_PID=$!
  set +m
  PIDS="$PIDS $LAST_PID"
}

py_jobs() {
  local cores jobs
  if [ -n "${PY_JOBS:-}" ]; then
    printf '%s' "$PY_JOBS"
    return 0
  fi
  cores="$(sysctl -n hw.ncpu 2>/dev/null || getconf _NPROCESSORS_ONLN 2>/dev/null || echo 2)"
  jobs=$((cores * 6 / 10))
  [ "$jobs" -ge 1 ] || jobs=1
  printf '%s' "$jobs"
}

# Only node and its launchers: anything else in that folder would shadow BASE_PATH.
link_node_tools() {
  local name
  mkdir -p "$WORK/p0/tools"
  for name in node npm npx corepack; do
    [ ! -x "$NODE_BIN/$name" ] || ln -s "$NODE_BIN/$name" "$WORK/p0/tools/$name"
  done
}

run_gate() {
  local start=$SECONDS base failed="" name
  require_node
  # A rerun that does not pass must not leave an older pass standing.
  rm -f "$STATE/passes/$TREE"

  trap cleanup EXIT
  trap 'exit 129' HUP
  trap 'exit 130' INT
  trap 'exit 143' TERM

  base="$(getconf DARWIN_USER_TEMP_DIR 2>/dev/null || true)"
  [ -d "$base" ] || base="/tmp"
  WORK="$(mktemp -d "${base%/}/mg.XXXXXX")"
  LOGS="$STATE/logs/$(date +%Y%m%d-%H%M%S)-$$"
  mkdir -p "$LOGS" "$STATE/npm-cache"

  say "gate for commit $COMMIT (tree $TREE), node $NODE_WANT, Python $PY_VERSION, macOS $MAC_VERSION, bash $BASH_VER"
  link_node_tools
  # Hard links would share object files with the source: cleanup's chmod, or a test, would
  # then change the real repository.
  clean_env git git clone --quiet --no-hardlinks --no-checkout "$COMMON" "$WORK/repo" || die "clone failed."
  clean_env git git -C "$WORK/repo" checkout --quiet --detach "$COMMIT" || die "checkout of $COMMIT failed."
  # Nothing under test may reach back into the source repository.
  clean_env git git -C "$WORK/repo" remote remove origin

  # One at a time: the app's renderer tests miss their timeouts beside the Python suite.
  start_part app env APP_CHECKS=tests-only bash .github/scripts/ci/05-app.sh
  wait "$LAST_PID" || failed="$failed app"
  start_part python env PY_SHARD=1 PY_SHARDS=1 PY_JOBS="$(py_jobs)" bash .github/scripts/ci/03-python.sh
  wait "$LAST_PID" || failed="$failed python"
  start_part contracts env PROVIDERS="claude opencode codex" bash .github/scripts/ci/provider/run-contracts.sh
  wait "$LAST_PID" || failed="$failed contracts"
  PIDS=""

  if [ -n "$failed" ]; then
    say "FAILED after $((SECONDS - start))s:$failed. Nothing was recorded." >&2
    for name in $failed; do say "  log: $LOGS/$name.log" >&2; done
    exit 1
  fi
  write_record "$((SECONDS - start))"
  rm -rf "$LOGS"
  cleanup
  say "PASSED in $((SECONDS - start))s; recorded for tree $TREE."
}

cmd_gate() {
  local mode="$1"
  open_repo
  resolve_commit "$2"
  drop_git_env
  is_mac || die "the gate runs on macOS only."
  detect_toolchain
  take_lock
  if [ "$mode" = "ensure" ] && pass_is_valid; then
    say "pass already recorded for tree $TREE."
    return 0
  fi
  run_gate
}

cmd_check() {
  open_repo
  resolve_commit "$1"
  drop_git_env
  is_mac || die "the gate runs on macOS only."
  detect_toolchain
  if pass_is_valid; then
    say "pass recorded for tree $TREE."
  else
    say "$REASON."
    return 1
  fi
}

# ── Hook ────────────────────────────────────────────────────────────────────

HOOKS_DIR=""
HOOKS_PROBLEM=""

# The hook lives in <common dir>/hooks and nowhere else, so it finds the gate from its own path.
find_hooks_dir() {
  local configured
  HOOKS_DIR="$COMMON/hooks"
  HOOKS_PROBLEM=""
  configured="$(git config --path --get core.hooksPath || true)"
  case "$configured" in
    "") return 0 ;;
    /*) if [ "${configured%/}" = "$HOOKS_DIR" ] || [ "$configured" -ef "$HOOKS_DIR" ]; then return 0; fi ;;
  esac
  HOOKS_PROBLEM="core.hooksPath is '$configured', not $HOOKS_DIR, so git would not run the gate's hook. Unset it with: git config --unset core.hooksPath"
}

is_ours() { [ -f "$1" ] && grep -qxF "$MARKER" "$1"; }

write_hook() {
  local target="$1" tmp
  tmp="$(mktemp "$HOOKS_DIR/.mac-gate.XXXXXX")"
  {
    printf '#!/usr/bin/env bash\n%s\n' "$MARKER"
    cat <<'HOOK'
# Written by helpers/mac-gate.sh install; remove with: mac-gate.sh uninstall
set -euo pipefail
hooks="$(cd "$(dirname "$0")" && pwd)"
chained="$hooks/pre-push.mac-gate-chained"
gate="${hooks%/*}/mac-gate/bin/pre-push"
input="$(mktemp)"
trap 'rm -f "$input"' EXIT
cat >"$input"
if [ -x "$chained" ]; then
  "$chained" "$@" <"$input" || exit $?
fi
if [ ! -f "$gate" ]; then
  echo "mac-gate: $gate is missing; run 'bash helpers/mac-gate.sh install' again." >&2
  exit 1
fi
bash "$gate" "$@" <"$input"
HOOK
  } >"$tmp"
  chmod 755 "$tmp"
  mv -f "$tmp" "$target"
}

source_of() {
  if [ "$1" = "pre-push" ] && [ -f "$SELF_DIR/git-hooks/pre-push" ]; then
    printf '%s' "$SELF_DIR/git-hooks/pre-push"
  else
    printf '%s' "$SELF_DIR/$1"
  fi
}

# The hook runs these copies, not the checkout's files, so it behaves the same from every
# worktree and on a branch that predates the gate.
copy_scripts() {
  local bin="$STATE/bin" name source tmp
  mkdir -p "$bin"
  for name in mac-gate.sh pre-push; do
    source="$(source_of "$name")"
    [ -f "$source" ] || die "$source not found."
    tmp="$(mktemp "$bin/.tmp.XXXXXX")"
    cp "$source" "$tmp"
    chmod 755 "$tmp"
    mv -f "$tmp" "$bin/$name"
  done
}

cmd_install() {
  local chain=0 hook
  case "${1:-}" in
    "") ;;
    --chain) chain=1 ;;
    *) usage ;;
  esac
  if ! is_mac; then
    say "not macOS: the gate is not needed here; nothing installed."
    return 0
  fi
  open_repo
  find_hooks_dir
  [ -z "$HOOKS_PROBLEM" ] || die "$HOOKS_PROBLEM"
  mkdir -p "$HOOKS_DIR"
  hook="$HOOKS_DIR/pre-push"
  if ! is_ours "$hook" && { [ -e "$hook" ] || [ -L "$hook" ]; }; then
    [ "$chain" -eq 1 ] || die "$hook already exists. Re-run with: install --chain (it keeps that hook and runs it first)."
    [ ! -e "$HOOKS_DIR/$CHAINED_NAME" ] && [ ! -L "$HOOKS_DIR/$CHAINED_NAME" ] \
      || die "$HOOKS_DIR/$CHAINED_NAME already exists; not overwriting it."
    copy_scripts
    mv "$hook" "$HOOKS_DIR/$CHAINED_NAME"
    say "existing hook kept as $HOOKS_DIR/$CHAINED_NAME."
    [ -x "$HOOKS_DIR/$CHAINED_NAME" ] || say "it is not executable, so it stays inactive, as before."
  else
    copy_scripts
  fi
  write_hook "$hook"
  say "installed $hook. Run install again to pick up changes to the gate scripts."
}

cmd_uninstall() {
  local hook
  open_repo
  find_hooks_dir
  hook="$HOOKS_DIR/pre-push"
  if [ -e "$hook" ] || [ -L "$hook" ]; then
    is_ours "$hook" || die "$hook was not written by mac-gate; not removing it."
    rm -f "$hook"
  fi
  if [ -e "$HOOKS_DIR/$CHAINED_NAME" ] || [ -L "$HOOKS_DIR/$CHAINED_NAME" ]; then
    mv "$HOOKS_DIR/$CHAINED_NAME" "$hook"
    say "restored the previous hook."
  fi
  rm -f "${STATE:?}/bin/mac-gate.sh" "${STATE:?}/bin/pre-push"
  rmdir "${STATE:?}/bin" 2>/dev/null || true
  say "uninstalled."
}

cmd_status() {
  local hook name source
  open_repo
  resolve_commit "$1"
  find_hooks_dir
  drop_git_env
  if ! is_mac; then
    say "not macOS: the gate is not needed here."
    return 0
  fi
  detect_toolchain
  say "commit $COMMIT, tree $TREE"
  say "node ${NODE_WANT:-?} ${NODE_BIN:-(not installed)}; Python $PY_VERSION; macOS $MAC_VERSION; bash $BASH_VER"
  if pass_is_valid; then
    say "valid pass:"
    sed 's/^/  /' "$STATE/passes/$TREE"
  else
    say "$REASON."
  fi
  hook="$HOOKS_DIR/pre-push"
  [ -z "$HOOKS_PROBLEM" ] || say "$HOOKS_PROBLEM"
  if is_ours "$hook"; then
    say "hook installed: $hook"
    for name in mac-gate.sh pre-push; do
      source="$(source_of "$name")"
      [ ! -f "$source" ] || cmp -s "$source" "$STATE/bin/$name" \
        || say "installed $name differs from $source; run install to update."
    done
  else
    say "hook not installed."
  fi
}

command_name="${1:-}"
[ $# -gt 0 ] && shift
case "$command_name" in
  run) [ $# -le 1 ] || usage; cmd_gate run "${1:-HEAD}" ;;
  ensure) [ $# -eq 1 ] || usage; cmd_gate ensure "$1" ;;
  check) [ $# -eq 1 ] || usage; cmd_check "$1" ;;
  status) [ $# -le 1 ] || usage; cmd_status "${1:-HEAD}" ;;
  install) [ $# -le 1 ] || usage; cmd_install "${1:-}" ;;
  uninstall) [ $# -eq 0 ] || usage; cmd_uninstall ;;
  *) usage ;;
esac
