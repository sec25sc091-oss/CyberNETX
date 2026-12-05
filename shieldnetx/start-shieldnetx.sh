#!/usr/bin/env bash
# Start the ShieldNetX services. Ctrl+C stops all of them.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
trap 'kill 0' EXIT

run() { # <dir> <port> [pip requirement args...]
  local dir="$ROOT/$1" port="$2"
  shift 2
  [ -d "$dir/.venv" ] || python3 -m venv "$dir/.venv"
  "$dir/.venv/bin/pip" install -q "$@"
  (cd "$dir" && .venv/bin/uvicorn main:app --host 127.0.0.1 --port "$port") &
}

run sentinel-backend 8000 -r "$ROOT/sentinel-backend/requirements.txt"
run malware-sandbox/backend 8005 -r "$ROOT/malware-sandbox/backend/requirements.txt"
run apk-analysis/backend 8010 -r "$ROOT/apk-analysis/backend/requirements.txt"
echo "Sentinel :8000  Sandbox :8005  APK analyzer :8010"
echo "Sentinel needs a one-time: sentinel-backend/.venv/bin/python -m playwright install chromium"
wait
