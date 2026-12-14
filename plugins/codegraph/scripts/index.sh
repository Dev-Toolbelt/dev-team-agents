#!/usr/bin/env bash
# CodeGraph plugin: build the project's index (`codegraph init` the first time, a full
# `codegraph index` after). The MCP server keeps the index current while a session runs, so
# this is the first build and the "rebuild from scratch" escape hatch, nothing more.
# Telemetry is off for every run started here (ADR-0075).
set -euo pipefail

export CODEGRAPH_TELEMETRY=0
ROOT="${DEVTEAM_PROJECT_ROOT:-$PWD}"
cd "$ROOT"

codegraph_bin="$(command -v codegraph 2>/dev/null || command -v codegraph.cmd 2>/dev/null || true)"
if [ -z "$codegraph_bin" ]; then
  echo "codegraph is not installed - run: devteam tools install codegraph" >&2
  exit 1
fi

# Relative path: the shell is already in the root, and a Windows `codegraph.cmd` runs through
# cmd.exe, which would re-interpret `&` or `^` in an absolute project path.
# stdin closed: nothing here may wait on a prompt.
if [ -d "$ROOT/.codegraph" ]; then
  "$codegraph_bin" index --quiet . </dev/null
else
  "$codegraph_bin" init . </dev/null
fi
echo "CodeGraph index ready in .codegraph/"
