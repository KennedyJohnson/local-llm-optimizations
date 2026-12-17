#!/usr/bin/env bash
# Config and README consistency checks; CI runs this on every PR.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 scripts/check_configs.py
