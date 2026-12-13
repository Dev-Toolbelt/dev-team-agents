#!/usr/bin/env bash
set -eu

payload="$(cat)"
command="$(python3 -c '
import json, sys
try:
    data = json.load(sys.stdin)
    if data.get("tool_name") != "Bash":
        raise SystemExit
    value = (data.get("tool_input") or {}).get("command")
    if isinstance(value, str):
        print(value)
except (ValueError, TypeError):
    pass
' <<<"$payload")"
[ -n "$command" ] || exit 0
codex_hook="$(python3 -c '
import json, sys
try:
    data = json.load(sys.stdin)
    print("1" if isinstance(data.get("turn_id"), str) and data.get("hook_event_name") == "PreToolUse" else "0")
except (ValueError, TypeError):
    print("0")
' <<<"$payload")"

rtk_name="rtk"
[ "${OS:-}" = "Windows_NT" ] && rtk_name="rtk.exe"
rtk_bin="${DEVTEAM_TOOLS_BIN:?managed tools directory is required}/$rtk_name"
python3 - "${DEVTEAM_TOOLS_HOME:?managed tools home is required}/rtk/.devteam-pinned" "$rtk_bin" <<'PY' || exit 0
import hashlib, json, pathlib, sys
data = json.loads(pathlib.Path(sys.argv[1]).read_text())
raise SystemExit(0 if data.get("version") == "1.3.0" and data.get("launchers", {}).get(pathlib.Path(sys.argv[2]).name) == hashlib.sha256(pathlib.Path(sys.argv[2]).read_bytes()).hexdigest() else 1)
PY
[ -x "$rtk_bin" ] || exit 0

rewritten="$("$rtk_bin" rewrite -- "$command" 2>/dev/null || true)"
[ -n "$rewritten" ] && [ "$rewritten" != "$command" ] || exit 0

printf %s "$rewritten" | RTK_CODEX_HOOK="$codex_hook" python3 -c '
import json, os, sys
output = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": {"command": sys.stdin.read()}}}
if os.environ.get("RTK_CODEX_HOOK") == "1":
    output["hookSpecificOutput"].update({"permissionDecision": "allow", "permissionDecisionReason": "RTK rewrote shell output; normal approval remains in effect."})
print(json.dumps(output))
'
