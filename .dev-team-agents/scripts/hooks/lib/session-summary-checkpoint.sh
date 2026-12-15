#!/usr/bin/env bash
set -euo pipefail

_checkpoint_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "${_checkpoint_dir}/session-summary-checkpoint.py" settle
