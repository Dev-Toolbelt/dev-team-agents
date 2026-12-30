#!/usr/bin/env bash
# verify-mac-notarised.sh — prove the macOS release artifact is what the cask claims.
#
# Mounts the dmg a USER would download and checks the app inside it the way Gatekeeper
# does, not the intermediate bundle electron-builder left in release/mac-universal:
#   1. codesign --verify --deep --strict          the signature is intact
#   2. codesign -dvv  -> "Developer ID Application" a real identity, not ad-hoc
#   3. xcrun stapler validate                     a notarisation ticket is attached
#   4. spctl -a -vvv -t exec                      Gatekeeper accepts it ("source=Notarized Developer ID")
# With a requirement the app must also meet it (codesign --verify -R), and with a version
# CFBundleShortVersionString must equal it. An .app is checked as it is, without mounting.
#
# Exit 0 only when every check passes. Any other outcome — including "cannot mount" — is a
# failure: this script exists so that nothing downstream calls an artifact notarised
# because credentials were present.
#
# Usage: verify-mac-notarised.sh <file.dmg | Name.app> [requirement [version]]
set -euo pipefail

TARGET="${1:-}"
REQUIREMENT="${2:-}"
VERSION="${3:-}"

if [ -d "$TARGET" ] && [ "${TARGET%.app}" != "$TARGET" ]; then
  APP="$TARGET"
else
  [ -f "$TARGET" ] || { echo "verify-mac-notarised: no such dmg or app: ${TARGET:-<none>}" >&2; exit 2; }
  MOUNT="$(mktemp -d /tmp/devteam-dmg.XXXXXX)"
  cleanup() {
    hdiutil detach "$MOUNT" -quiet -force >/dev/null 2>&1 || true
    rmdir "$MOUNT" >/dev/null 2>&1 || true
  }
  trap cleanup EXIT
  hdiutil attach "$TARGET" -nobrowse -readonly -noverify -mountpoint "$MOUNT" -quiet
  APP="$(find "$MOUNT" -maxdepth 1 -name '*.app' -print -quit)"
  [ -n "$APP" ] || { echo "verify-mac-notarised: no .app inside $TARGET" >&2; exit 1; }
fi
echo "app: $APP"

fail=0
step() {
  local label="$1"; shift
  if "$@"; then echo "PASS  $label"; else echo "FAIL  $label"; fail=1; fi
}

# Captured, then matched in the shell: under pipefail, `… | tee | grep -q` failed on a
# correctly signed app, because grep -q exits at the first match and tee then dies of SIGPIPE.
has_developer_id() {
  local details
  details=$(codesign -dvv "$APP" 2>&1) || { printf '%s\n' "$details" >&2; return 1; }
  printf '%s\n' "$details" >&2
  case "$details" in
    *'Authority=Developer ID Application'*) return 0 ;;
    *) return 1 ;;
  esac
}

has_version() {
  [ "$(plutil -extract CFBundleShortVersionString raw -o - "$APP/Contents/Info.plist")" = "$VERSION" ]
}

step "codesign --verify --deep --strict" codesign --verify --deep --strict --verbose=2 "$APP"
step "signed with a Developer ID Application identity (not ad-hoc)" has_developer_id
step "xcrun stapler validate" xcrun stapler validate "$APP"
step "spctl -a -vvv -t exec (Gatekeeper assessment)" spctl -a -vvv -t exec "$APP"
[ -z "$REQUIREMENT" ] || step "meets the signing requirement" codesign --verify -R "=$REQUIREMENT" "$APP"
[ -z "$VERSION" ] || step "CFBundleShortVersionString is $VERSION" has_version

if [ "$fail" -ne 0 ]; then
  echo "verify-mac-notarised: $APP is NOT signed and notarised." >&2
  exit 1
fi
echo "verify-mac-notarised: signed and notarised."
