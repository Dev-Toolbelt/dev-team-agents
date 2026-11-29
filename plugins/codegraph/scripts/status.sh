#!/usr/bin/env bash
# CodeGraph plugin status: one JSON object {"summary": str, "facts": [{"label","value","tone"?}]}.
# Cheap by contract (runs on every `plugin list`): reads the index file, never runs codegraph.
# Always exits 0 with valid JSON.
set -uo pipefail

ROOT="${DEVTEAM_PROJECT_ROOT:-$(pwd)}"
DB="$ROOT/.codegraph/codegraph.db"

if [ ! -f "$DB" ]; then
  printf '{"summary":"No index yet - run Build index","facts":[{"label":".codegraph/codegraph.db","value":"missing","tone":"warning"}]}\n'
  exit 0
fi

epoch="$(stat -c %Y "$DB" 2>/dev/null || stat -f %m "$DB" 2>/dev/null || true)"
when=""
case "$epoch" in
  ''|*[!0-9]*) ;;
  *) when="$(date -d "@$epoch" '+%Y-%m-%d %H:%M' 2>/dev/null || date -r "$epoch" '+%Y-%m-%d %H:%M' 2>/dev/null || true)" ;;
esac
[ -n "$when" ] || when="unknown"
printf '{"summary":"Index present, updated %s","facts":[{"label":".codegraph/codegraph.db","value":"present","tone":"positive"},{"label":"Last update","value":"%s"}]}\n' "$when" "$when"
exit 0
