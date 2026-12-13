#!/usr/bin/env bash
set -eu
rtk_name="rtk"
[ "${OS:-}" = "Windows_NT" ] && rtk_name="rtk.exe"
rtk_bin="${DEVTEAM_TOOLS_BIN:?managed tools directory is required}/$rtk_name"
python3 - "${DEVTEAM_TOOLS_HOME:?managed tools home is required}/rtk/.devteam-pinned" "$rtk_bin" <<'PY' || { echo '{"ready":false,"summary":"RTK is not installed"}'; exit 0; }
import hashlib, json, pathlib, sys
data = json.loads(pathlib.Path(sys.argv[1]).read_text())
raise SystemExit(0 if data.get("version") == "1.3.0" and data.get("launchers", {}).get(pathlib.Path(sys.argv[2]).name) == hashlib.sha256(pathlib.Path(sys.argv[2]).read_bytes()).hexdigest() else 1)
PY
[ -x "$rtk_bin" ] || { echo '{"ready":false,"summary":"RTK is not installed"}'; exit 0; }
version="$($rtk_bin --version 2>/dev/null || true)"
printf '{"ready":true,"summary":"%s"}\n' "${version//\"/}"
