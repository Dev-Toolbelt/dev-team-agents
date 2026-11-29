#!/usr/bin/env bash
# CodeGraph plugin: build the project's index (`codegraph init` the first time, a full
# `codegraph index` after). The MCP server keeps the index current while a session runs, so
# this is the first build and the "rebuild from scratch" escape hatch, nothing more.
# Telemetry is off for every run started here (ADR-0075).
set -euo pipefail

export CODEGRAPH_TELEMETRY=0
ROOT="${DEVTEAM_PROJECT_ROOT:-$PWD}"
cd "$ROOT"

if ! command -v codegraph >/dev/null 2>&1; then
  echo "codegraph is not installed - run: devteam tools install codegraph" >&2
  exit 1
fi

# stdin closed: nothing here may wait on a prompt.
if [ -d "$ROOT/.codegraph" ]; then
  codegraph index --quiet "$ROOT" </dev/null
else
  codegraph init "$ROOT" </dev/null
fi
echo "CodeGraph index ready in .codegraph/"
