#!/usr/bin/env bash
# Quick local gate only: compileall + hassfest + pytest in standard mode.
# It does NOT run the full .github/workflows matrix: loopback mode, the
# Playwright/browser panel tests, HACS validation, lint, and coverage are
# CI-only. Use it as a fast pre-push check, not as CI parity.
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

docker run --rm -v "$REPO_ROOT:/github/workspace" ghcr.io/home-assistant/hassfest@sha256:450d0e1130549d12b0a41b48c7aa0fa4f3e16dea9c704ccc8d72b321e7ea7393

export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
"$PY" -m pytest -p pytest_asyncio.plugin -q "$@"