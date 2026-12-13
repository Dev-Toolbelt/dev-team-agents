#!/usr/bin/env bash
# Project-local provider entrypoint for a pinned managed plugin executable.
set -eu

expected_version=""
if [ "${1:-}" = "--pin-version" ]; then
  expected_version="${2:?pinned version is required}"
  shift 2
fi
tool="${1:?managed tool name is required}"
shift
if [ "${OS:-}" = "Windows_NT" ]; then
  tool_bin="${LOCALAPPDATA:-$HOME/AppData/Local}/Programs/devteam/bin"
  tool_home="${LOCALAPPDATA:-$HOME/AppData/Local}/devteam/tools"
else
  tool_bin="${DEVTEAM_BIN_DIR:-$HOME/.local/bin}"
  tool_home="${DEVTEAM_TOOLS_HOME:-${DEVTEAM_CLI_HOME:-$HOME/.local/share/devteam}/tools}"
fi
export PATH="$tool_bin:$PATH"

record_tool="$tool"
[ "$tool" = "context-mode-mcp" ] && record_tool="context-mode"
launcher="$tool_bin/$tool"
[ "${OS:-}" = "Windows_NT" ] && launcher="$tool_bin/$tool.cmd"
python3 - "$tool_home/$record_tool/.devteam-pinned" "$launcher" "$expected_version" <<'PY' || { echo "dev-team-agents: managed tool '$tool' is not installed at its pinned version" >&2; exit 127; }
import hashlib, json, pathlib, sys
record, launcher, version = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), sys.argv[3]
data = json.loads(record.read_text())
if data.get("version") != version or data.get("launchers", {}).get(launcher.name) != hashlib.sha256(launcher.read_bytes()).hexdigest():
    raise SystemExit(1)
PY

if [ "${OS:-}" = "Windows_NT" ] && [ -f "$tool_bin/$tool.cmd" ]; then
  exec "$tool_bin/$tool.cmd" "$@"
fi
[ -x "$tool_bin/$tool" ] || { echo "dev-team-agents: managed tool '$tool' is not installed" >&2; exit 127; }
exec "$tool_bin/$tool" "$@"
