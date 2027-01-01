#!/usr/bin/env bash
# Create/update the Dev VM venv that matches GitHub Actions Tests (standard matrix).
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENV="${XSENSE_CI_VENV:-/root/codex-work/venvs/ha-xsense-ci-2026.12.2}"

if [[ ! -d "$VENV" ]]; then
  uv venv "$VENV" --python 3.14
fi
uv pip install --python "$VENV/bin/python" \
  -r "$REPO_ROOT/requirements-runtime.txt" \
  -r "$REPO_ROOT/requirements-test.txt" \
  "homeassistant==2026.12.2"

echo "CI venv ready: $VENV"
echo "Activate: source $VENV/bin/activate"