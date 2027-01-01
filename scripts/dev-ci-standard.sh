#!/usr/bin/env bash
# Run the same checks as .github/workflows (validate-hassfest + pytest standard).
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENV="${XSENSE_CI_VENV:-/root/codex-work/venvs/ha-xsense-ci-2026.12.2}"
PY="$VENV/bin/python"

if [[ ! -x "$PY" ]]; then
  echo "Missing CI venv. Run: $REPO_ROOT/scripts/dev-ci-setup.sh" >&2
  exit 1
fi

cd "$REPO_ROOT"
"$PY" -m compileall -q custom_components tests

docker run --rm -v "$REPO_ROOT:/github/workspace" ghcr.io/home-assistant/hassfest

export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
"$PY" -m pytest -p pytest_asyncio.plugin -q "$@"