#!/usr/bin/env bash
# mac-release.sh — Build, sign, notarise and upload the macOS app of one release, on the
# maintainer's Mac. Contributor-only (never shipped). Plan: docs/development/plan-macos-off-ci.md
#
# Usage:
#   mac-release.sh <version> [commit] [--dry-run]
#
# <version> is app/package.json's at [commit] (default: HEAD). The files go to a DRAFT release
# of app-v<version>, mac-build.json last; this script never creates the tag and never touches a
# published release. --dry-run builds, signs, notarises and verifies, and uploads nothing; the
# release preconditions (main, CI, gate, tag) then only warn. Running it again is safe.
#
# One-time setup: a "Developer ID Application" identity in the login keychain, and
#   xcrun notarytool store-credentials devteam-notary
# APPLE_KEYCHAIN_PROFILE (default devteam-notary), APPLE_KEYCHAIN and MAC_RELEASE_IDENTITY
# (name or SHA-1, needed only with several identities) override the defaults.
#
# This is not a sandbox: dependency and build code runs under your account, near the identity.
set -euo pipefail

SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
ROOT="$(dirname "$SELF_DIR")"
BASE_PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
# The project's Developer ID team and bundle id, both readable in every signed app.
TEAM="3YUPW966XU"
APP_ID="com.devtoolbelt.dev-team-agents-app"

say() { printf 'mac-release: %s\n' "$*"; }
die() { printf 'mac-release: %s\n' "$*" >&2; exit 1; }
usage() {
  sed -n '/^# Usage:/,/^#$/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' >&2
  exit 2
}

VERSION=""
REV=""
DRY_RUN=0
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN=1 ;;
    -*) usage ;;
    *) if [ -z "$VERSION" ]; then VERSION="$arg"; elif [ -z "$REV" ]; then REV="$arg"; else usage; fi ;;
  esac
done
[ -n "$VERSION" ] || usage
printf '%s\n' "$VERSION" | grep -Eqx '[0-9]+\.[0-9]+\.[0-9]+' || die "not a version (X.Y.Z): $VERSION"
TAG="app-v$VERSION"
DMG="dev-team-agents-$VERSION.dmg"
ZIP="dev-team-agents-$VERSION-mac.zip"
# What a draft of this tag may hold: these files and what app-publish adds.
NAME_ARGS=()
for name in mac-build.json "$DMG" "$ZIP" latest-mac.yml SHA256SUMS.txt latest.yml; do
  NAME_ARGS+=(--name "$name")
done
for suffix in "" -x64 -arm64; do
  NAME_ARGS+=(--name "dev-team-agents-Setup-$VERSION$suffix.exe")
  NAME_ARGS+=(--name "dev-team-agents-Setup-$VERSION$suffix.exe.blockmap")
done

# A release precondition: fatal for a release, a warning for a rehearsal.
unmet() {
  [ "$DRY_RUN" -eq 1 ] || die "$*"
  say "dry run, ignored: $*"
}

[ "$(uname -s)" = "Darwin" ] || die "the macOS app is built on macOS only."
command -v gh >/dev/null 2>&1 || die "gh is not installed."

# ── Repository ──────────────────────────────────────────────────────────────

cd "$ROOT"
COMMON="$(cd "$(git rev-parse --git-common-dir)" && pwd -P)" || die "not inside a git repository."
COMMIT="$(git rev-parse --verify --quiet --end-of-options "${REV:-HEAD}^{commit}")" || die "not a commit: ${REV:-HEAD}"
for var in $(git rev-parse --local-env-vars); do unset "$var"; done
STATE="$COMMON/mac-release"

URL="$(git remote get-url origin)" || die "no origin remote."
SLUG="$(printf '%s\n' "$URL" \
  | sed -nE 's#^(git@github\.com:|ssh://git@github\.com/|https://([^/@]+@)?github\.com/)([A-Za-z0-9._-]+/[A-Za-z0-9._-]+)/?$#\3#p')"
SLUG="${SLUG%.git}"
[ -n "$SLUG" ] || die "origin is not a github.com repository."

PACKAGE_VERSION="$(git show "$COMMIT:app/package.json" \
  | env -i PATH="$BASE_PATH" python3 -I -c 'import json, sys; print(json.load(sys.stdin)["version"])')" \
  || die "could not read app/package.json at $COMMIT."
[ "$PACKAGE_VERSION" = "$VERSION" ] || die "app/package.json at $COMMIT says $PACKAGE_VERSION, not $VERSION."

# ── Release preconditions ───────────────────────────────────────────────────

check_tag() {
  local refs remote_commit local_commit
  refs="$(git ls-remote origin "refs/tags/$TAG" "refs/tags/$TAG^{}")" || die "could not list the tags of origin."
  # The peeled line of an annotated tag sorts last.
  remote_commit="$(printf '%s\n' "$refs" | sed -n '$s/[[:space:]].*//p')"
  local_commit="$(git rev-parse --verify --quiet "refs/tags/$TAG^{commit}" || true)"
  if [ -n "$remote_commit" ] && [ "$remote_commit" != "$COMMIT" ]; then
    unmet "the tag $TAG is already on origin at $remote_commit. Bump the version."
  fi
  if [ -n "$local_commit" ] && [ "$local_commit" != "$COMMIT" ]; then
    unmet "a local tag $TAG points at $local_commit, not $COMMIT."
  fi
}

# Drafts are not found by the releases/tags endpoint, so list them all.
releases() {
  gh api --hostname github.com --paginate "repos/$SLUG/releases?per_page=100" \
    --jq ".[] | select(.tag_name == \"$TAG\")"
}

helper() { env -i PATH="$BASE_PATH" python3 -I "$ROOT/.github/scripts/release/mac_release.py" "$@"; }

RELEASE_STATE=""
check_release() {
  local json
  json="$(releases)" || die "could not list the releases of $SLUG (check: gh auth status)."
  RELEASE_STATE="$(printf '%s\n' "$json" | helper release-state --tag "$TAG")" \
    || die "the release of $TAG cannot take this build."
}

# A run that has not ended could publish while the files are being replaced.
check_run() {
  local live
  live="$(gh api --hostname github.com --paginate "repos/$SLUG/actions/workflows/release.yml/runs?branch=$TAG&per_page=100" \
    --jq ".workflow_runs[] | select(.head_branch == \"$TAG\" and .status != \"completed\") | .html_url")" \
    || die "could not list the Release runs of $TAG."
  [ -z "$live" ] || die "a Release run of $TAG has not ended: $live
Wait for it to end or cancel it, then run this script again."
}

CURRENT=""
check_assets() {
  CURRENT="$(releases)" || die "could not list the releases of $SLUG."
  printf '%s\n' "$CURRENT" | helper check-assets --tag "$TAG" "${NAME_ARGS[@]}" \
    || die "fix the draft, then run this script again."
}

say "release $TAG from commit $COMMIT of $SLUG"
if git fetch --quiet --no-tags origin refs/heads/main; then
  git merge-base --is-ancestor "$COMMIT" FETCH_HEAD || unmet "$COMMIT is not on origin/main."
else
  unmet "could not fetch origin/main."
fi
GH_HOST=github.com python3 -I "$ROOT/.github/scripts/ci/ci_runs.py" wait-green \
  --repo "$SLUG" --sha "$COMMIT" --workflow ci.yml --branch main \
  --timeout-minutes 0 --missing-minutes 0 --interval 1 \
  || unmet "the CI run of main for $COMMIT is not green."
bash "$SELF_DIR/mac-gate.sh" check "$COMMIT" \
  || unmet "no macOS gate pass. Run: bash helpers/mac-gate.sh run $COMMIT"
check_tag
if [ "$DRY_RUN" -eq 0 ]; then
  check_release
  check_run
  check_assets
fi

# ── Signing preflight, before anything is built ─────────────────────────────

IDENTITIES="$(security find-identity -v -p codesigning \
  | grep '"Developer ID Application:' | grep -F "($TEAM)\"" || true)"
if [ -n "${MAC_RELEASE_IDENTITY:-}" ]; then
  IDENTITIES="$(printf '%s\n' "$IDENTITIES" | grep -F -- "$MAC_RELEASE_IDENTITY" || true)"
fi
IDENTITY="$(printf '%s\n' "$IDENTITIES" | awk 'NF { print $2 }' | sort -u)"
[ -n "$IDENTITY" ] \
  || die "no valid Developer ID Application identity of team $TEAM (see: security find-identity -v -p codesigning)."
[ "$(printf '%s\n' "$IDENTITY" | wc -l | tr -d ' ')" = "1" ] \
  || die "several Developer ID Application identities; set MAC_RELEASE_IDENTITY to one SHA-1."

PROFILE="${APPLE_KEYCHAIN_PROFILE:-devteam-notary}"
KEYCHAIN_ARGS=()
[ -z "${APPLE_KEYCHAIN:-}" ] || KEYCHAIN_ARGS=(--keychain "$APPLE_KEYCHAIN")
xcrun notarytool history --keychain-profile "$PROFILE" ${KEYCHAIN_ARGS[@]+"${KEYCHAIN_ARGS[@]}"} >/dev/null \
  || die "the notarytool profile '$PROFILE' does not work. Create it: xcrun notarytool store-credentials $PROFILE"

# ── Toolchain and clean clone ───────────────────────────────────────────────

NODE_WANT="$(git show "$COMMIT:app/.nvmrc" | sed -e 's/#.*//' -e 's/[[:space:]]//g' -e 's/^v//' | grep . | head -1 || true)"
printf '%s\n' "$NODE_WANT" | grep -Eqx '[0-9]+\.[0-9]+\.[0-9]+' || die "app/.nvmrc has no exact version."
NODE="$(command -v node 2>/dev/null || true)"
if [ -n "$NODE" ] && [ "$("$NODE" --version)" = "v$NODE_WANT" ]; then
  NODE_BIN="$(cd "$(dirname "$NODE")" && pwd)"
else
  NODE_BIN="${NVM_DIR:-$HOME/.nvm}/versions/node/v$NODE_WANT/bin"
  [ -x "$NODE_BIN/node" ] || die "node $NODE_WANT is not installed. Run: nvm install $NODE_WANT"
fi

# One run at a time: the draft and the output folder are shared.
mkdir -p "$STATE/npm-cache"
exec 9>>"$STATE/lock"
env -i PATH="$BASE_PATH" python3 -I -c 'import fcntl; fcntl.flock(9, fcntl.LOCK_EX | fcntl.LOCK_NB)' \
  || die "another mac-release run holds the lock."

WORK=""
cleanup() {
  if [ -n "$WORK" ] && [ -d "$WORK" ]; then
    chmod -R u+w "$WORK" 2>/dev/null || true
    rm -rf "$WORK" 2>/dev/null || say "could not remove $WORK"
  fi
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
WORK="$(mktemp -d "${TMPDIR:-/tmp}/mr.XXXXXX")"
mkdir -p "$WORK/home" "$WORK/tmp" "$WORK/tools"
for name in node npm npx corepack; do
  [ ! -x "$NODE_BIN/$name" ] || ln -s "$NODE_BIN/$name" "$WORK/tools/$name"
done

# Allowlisted environment: no token and no credential. HOME is a throwaway one.
clean_env() {
  env -i PATH="$WORK/tools:$BASE_PATH" HOME="$WORK/home" TMPDIR="$WORK/tmp" \
    USER="$(id -un)" LOGNAME="$(id -un)" SHELL=/bin/bash LANG=en_US.UTF-8 CI=true \
    npm_config_cache="$STATE/npm-cache" "$@"
}

REPO="$WORK/repo"
clean_env git clone --quiet --no-hardlinks --no-checkout "$COMMON" "$REPO" || die "clone failed."
clean_env git -C "$REPO" checkout --quiet --detach "$COMMIT" || die "checkout of $COMMIT failed."
clean_env git -C "$REPO" remote remove origin
[ -f "$REPO/packaging/cli-update-public-key.pem" ] || die "$COMMIT has no packaging/cli-update-public-key.pem."

# ── Build without credentials, then package with them ───────────────────────

cd "$REPO"
clean_env node .github/scripts/release/stamp-code-signed.cjs app/src/main/build-info.ts
clean_env CLI_UPDATE_PUBLIC_KEY="$(cat packaging/cli-update-public-key.pem)" \
  node .github/scripts/release/stamp-cli-update-key.cjs app/src/main/updateTrustKey.ts
cd "$REPO/app"
clean_env npm ci --ignore-scripts || die "npm ci failed."
clean_env npm run build || die "the build failed."

# Caches of this run only: nothing from ~/Library/Caches may end up in the signed app.
# The Electron zip cache has no variable, only the electronDownload.cache setting.
mkdir "$WORK/builder-cache" "$WORK/electron-cache"

# The real HOME, because the login keychain is found through it. forceCodeSigning makes a
# missing identity fail instead of producing an unsigned app with a warning.
say "packaging, signing and notarising (macOS may ask to let codesign use the key)"
env -i PATH="$WORK/tools:$BASE_PATH" HOME="$HOME" TMPDIR="$WORK/tmp" \
  USER="$(id -un)" LOGNAME="$(id -un)" SHELL=/bin/bash LANG=en_US.UTF-8 \
  npm_config_cache="$STATE/npm-cache" npm_config_userconfig=/dev/null \
  ELECTRON_BUILDER_CACHE="$WORK/builder-cache" \
  CSC_NAME="$IDENTITY" APPLE_KEYCHAIN_PROFILE="$PROFILE" \
  ${APPLE_KEYCHAIN:+APPLE_KEYCHAIN="$APPLE_KEYCHAIN"} \
  node_modules/.bin/electron-builder --mac --publish never --config.mac.forceCodeSigning \
  --config.electronDownload.cache="$WORK/electron-cache" \
  || die "packaging, signing or notarisation failed; nothing was uploaded."

# ── Verify ──────────────────────────────────────────────────────────────────

grep -q '"mac": "signed-notarised"' release/signing-status.json \
  || die "the build is not reported as signed and notarised; nothing was uploaded."
REQUIREMENT="identifier \"$APP_ID\" and anchor apple generic\
 and certificate 1[field.1.2.840.113635.100.6.2.6] exists\
 and certificate leaf[field.1.2.840.113635.100.6.1.13] exists\
 and certificate leaf[subject.OU] = \"$TEAM\""
VERIFY="$REPO/.github/scripts/release/verify-mac-notarised.sh"
bash "$VERIFY" "release/$DMG" "$REQUIREMENT" "$VERSION" || die "the dmg did not verify; nothing was uploaded."
# The updater installs the zip, not the dmg.
mkdir "$WORK/unzipped"
ditto -x -k "release/$ZIP" "$WORK/unzipped"
APP="$(find "$WORK/unzipped" -maxdepth 1 -name '*.app' -print -quit)"
[ -n "$APP" ] || die "no .app inside $ZIP."
bash "$VERIFY" "$APP" "$REQUIREMENT" "$VERSION" || die "the app inside $ZIP did not verify; nothing was uploaded."

OUT="$STATE/out/$VERSION"
rm -rf "${OUT:?}"
mkdir -p "$OUT"
cp "release/$DMG" "release/$ZIP" release/latest-mac.yml "$OUT/"
helper write --dir "$OUT" --version "$VERSION" --commit "$COMMIT"
helper verify --dir "$OUT" --version "$VERSION" --commit "$COMMIT"
cd "$ROOT"

if [ "$DRY_RUN" -eq 1 ]; then
  say "dry run passed; nothing was uploaded. Files: $OUT"
  exit 0
fi

# ── Upload to the draft ─────────────────────────────────────────────────────

retry() {
  local attempt
  for attempt in 1 2 3 4 5; do
    if "$@"; then return 0; fi
    [ "$attempt" -eq 5 ] || sleep $((attempt * 5))
  done
  die "failed: $*. The draft is incomplete; run this script again."
}
draft_listed() { [ -n "$(releases)" ]; }
# Publication can happen at any moment, and a published release is never written to.
still_a_draft() {
  check_release
  [ "$RELEASE_STATE" = "draft" ] || die "the draft release of $TAG is gone; run this script again."
}
upload() {
  local json state
  # A failed or empty listing is left to retry; a release that refuses the build stops here.
  json="$(releases)" || return 1
  state="$(printf '%s\n' "$json" | helper release-state --tag "$TAG")" \
    || die "the release of $TAG cannot take this build."
  [ "$state" = "draft" ] || return 1
  gh release upload "$TAG" "$@" --repo "$SLUG" --clobber
}

# The build took a while: look again.
check_tag
check_release
check_run
if [ "$RELEASE_STATE" = "none" ]; then
  gh release create "$TAG" --repo "$SLUG" --draft --prerelease --target "$COMMIT" \
    --title "Dev Team Agents $VERSION" --notes "Draft: the Mac build waits for the tag." \
    || die "could not create the draft release."
  retry draft_listed
fi
check_assets
# An old manifest must not stand beside new files.
case "$CURRENT" in
  *'"name":"mac-build.json"'*)
    still_a_draft
    gh release delete-asset "$TAG" mac-build.json --repo "$SLUG" --yes || die "could not remove the old mac-build.json." ;;
esac
retry upload "$OUT/$DMG" "$OUT/$ZIP" "$OUT/latest-mac.yml"
# Last: its presence says the three files above are complete.
retry upload "$OUT/mac-build.json"

say "uploaded to the draft release of $TAG. Now create and push the tag:"
printf '  git tag %s %s\n  git push origin %s\n' "$TAG" "$COMMIT" "$TAG"
say "if the tag is already pushed, re-run the failed jobs of its Release run instead."
