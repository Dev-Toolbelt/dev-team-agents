#!/usr/bin/env bash
set -eu
context_mode="${DEVTEAM_TOOLS_BIN:?managed tools directory is required}/context-mode"
python3 - "${DEVTEAM_TOOLS_HOME:?managed tools home is required}/context-mode/.devteam-pinned" "$context_mode" <<'PY' || { echo '{"ready":false,"summary":"Context Mode is not installed"}'; exit 0; }
import hashlib, json, pathlib, sys
data = json.loads(pathlib.Path(sys.argv[1]).read_text())
raise SystemExit(0 if data.get("version") == "2.2.17" and data.get("launchers", {}).get(pathlib.Path(sys.argv[2]).name) == hashlib.sha256(pathlib.Path(sys.argv[2]).read_bytes()).hexdigest() else 1)
PY
[ -x "$context_mode" ] || { echo '{"ready":false,"summary":"Context Mode is not installed"}'; exit 0; }
version="$($context_mode --version 2>/dev/null || true)"
printf '{"ready":true,"summary":"%s"}\n' "${version//\"/}"
