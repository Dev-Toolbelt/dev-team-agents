#!/usr/bin/env bash
# 03-python.sh — python gate for the devteam CLI.
#
# Until v3 the repository had NO python check at all: 01-lint.sh runs shellcheck
# over `scripts` and `helpers`, and shellcheck does not read `*.py`. The most
# complex logic in the tree (store resolution, bind, migration) is now python, so
# a syntax error or a broken invariant would have reached users unseen.
#
# Blocking by policy: the tree is clean today, and both checks are deterministic.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$REPO_ROOT"

SHARD="${PY_SHARD:-1}"
TOTAL="${PY_SHARDS:-1}"

# Byte-compile once per leg: the result does not depend on which shard runs it.
if [ "$SHARD" = "1" ]; then
  echo "─ python: byte-compile ─────────────────────────────────────"
  python3 -m compileall -q scripts/lib/devteam scripts/lib/render_provider.py
  python3 -m py_compile scripts/cli/devteam
  echo "  compiled OK"
fi

echo "─ python: unit tests (shard $SHARD of $TOTAL) ──────────────────"
# Neither -v nor a `tail` window: with -v the per-test lines fill any window, and
# a truncated log drops exactly the traceback an operator needs. unittest's
# default output is already compact and puts every failure at the end.
# python_shards.py runs the same unittest discovery split into PY_SHARDS parts
# (default 1: the whole suite) and writes per-module seconds to PY_TIMINGS_OUT. PY_JOBS (a
# number or `auto`, default 1) runs that many modules at once, each in a subprocess of its own
# with its own HOME and temp directory; 1 is the sequential single-process run.
python3 --version
python3 .github/scripts/ci/python_shards.py run \
  --shard "$SHARD" --total "$TOTAL" --jobs "${PY_JOBS:-1}" --timings-out "${PY_TIMINGS_OUT:-}"

echo ""
echo "python OK ✓"
