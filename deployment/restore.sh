#!/usr/bin/env bash
set -euo pipefail
release=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$release"
exec .venv/bin/python -m deployment.maintenance restore "$@"
