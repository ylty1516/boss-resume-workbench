#!/usr/bin/env bash
# macOS helper: start the local WebUI on loopback.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PORT="${BOSS_RESUME_FILTER_WEBUI_PORT:-8098}"
export BOSS_RESUME_FILTER_DATA_DIR="${BOSS_RESUME_FILTER_DATA_DIR:-$ROOT}"

if [[ -z "${BOSS_RESUME_FILTER_BROWSER_PATH:-}" ]]; then
  if [[ -d "/Applications/Google Chrome.app" ]]; then
    export BOSS_RESUME_FILTER_BROWSER_PATH="/Applications/Google Chrome.app"
  elif [[ -d "/Applications/Microsoft Edge.app" ]]; then
    export BOSS_RESUME_FILTER_BROWSER_PATH="/Applications/Microsoft Edge.app"
  fi
fi

if [[ -f "$ROOT/.venv/bin/activate" ]]; then
  # shellcheck disable=SC1091
  source "$ROOT/.venv/bin/activate"
fi

echo "Starting WebUI on http://127.0.0.1:${PORT}"
echo "Data dir: $BOSS_RESUME_FILTER_DATA_DIR"
echo "Browser: ${BOSS_RESUME_FILTER_BROWSER_PATH:-auto}"
exec python bossmaster.py --webui --webui-port "$PORT"
