#!/usr/bin/env bash
set -euo pipefail
release=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
exec timeout 8 "$release/.venv/bin/python" "$release/main.py" --env-file "${1:-/etc/movie-ticket-monitor/.env}" --health
