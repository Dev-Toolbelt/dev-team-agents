#!/usr/bin/env bash
# run-contracts.sh — Render, check and install each provider in $PROVIDERS, one after the other.
# Usage: PROVIDERS="claude opencode codex" bash run-contracts.sh
#
# Every provider runs even after one fails, each with a HOME of its own (as on a machine of its
# own), the log is grouped per provider, and the failed ones are named at the end. The Linux
# `provider-contracts` job and the local Mac gate (helpers/mac-gate.sh) both call it with all
# of them.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
STEPS="$REPO_ROOT/.github/scripts/ci/provider"

[ -n "${PROVIDERS:-}" ] || { echo "::error::No provider in this matrix row."; exit 1; }
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
failed=""
for provider in $PROVIDERS; do
  echo "::group::${provider}"
  staging="$work/staging-${provider}"
  fixture="$work/fixture-${provider}"
  mkdir -p "$staging" "$fixture"
  HOME="$(mktemp -d "$work/home.XXXXXX")"
  export HOME
  if bash "$STEPS/10-render.sh" "$provider" "$REPO_ROOT" "$staging" \
    && bash "$STEPS/20-attendance.sh" "$provider" "$REPO_ROOT" "$staging" \
    && bash "$STEPS/30-contract.sh" "$provider" "$REPO_ROOT" "$staging" \
    && bash "$STEPS/40-install-fixture.sh" "$provider" "$REPO_ROOT" "$fixture" \
    && bash "$STEPS/50-validate-installed.sh" "$provider" "$REPO_ROOT" "$fixture"; then
    echo "${provider}: contract OK"
  else
    failed="${failed} ${provider}"
    echo "::error::Provider contract failed for ${provider}"
  fi
  echo "::endgroup::"
done
if [ -n "$failed" ]; then
  echo "::error::Provider contract failed for:${failed}"
  exit 1
fi
