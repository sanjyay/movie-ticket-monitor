#!/usr/bin/env bash
set -euo pipefail
release=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
env_file=${1:-/etc/movie-ticket-monitor/.env}
"$release/.venv/bin/python" --version
"$release/.venv/bin/python" -m playwright --version
"$release/.venv/bin/python" "$release/main.py" --env-file "$env_file" --status
"$release/.venv/bin/python" "$release/main.py" --env-file "$env_file" --metrics
