#!/usr/bin/env bash
# Start iSigma from Bash: macOS, Linux, or Git Bash on Windows.
# The first run creates the virtual environment and installs everything (2–3 minutes).
set -e
cd "$(dirname "$0")"

# Find Python (on Windows "python3" is often a Microsoft Store shortcut that does not work)
if python --version >/dev/null 2>&1; then PY=python
elif python3 --version >/dev/null 2>&1; then PY=python3
else echo "Python 3.10+ is required: https://www.python.org/downloads/"; exit 1; fi

# Windows virtual environments use Scripts/, macOS and Linux use bin/
if [ -d .venv/Scripts ] || [[ "$(uname -s)" == MINGW* || "$(uname -s)" == MSYS* || "$(uname -s)" == CYGWIN* ]]; then
  VPY=.venv/Scripts/python
else
  VPY=.venv/bin/python
fi

if [ ! -x "$VPY" ] && [ ! -f "$VPY.exe" ]; then
  echo "First run: creating .venv and installing packages..."
  $PY -m venv .venv
  $VPY -m pip install -r backend/requirements.txt
  if [[ "$(uname -s)" == Linux ]]; then $VPY -m playwright install --with-deps chromium
  else $VPY -m playwright install chromium; fi
fi
[ -f .env ] || cp .env.example .env

PORT="${PORT:-8000}"

# An older iSigma still running (e.g. in another terminal) would keep serving the old version: stop it first.
if curl -s --max-time 3 "http://127.0.0.1:$PORT/api/health" 2>/dev/null | grep -q '"version"'; then
  if command -v powershell.exe >/dev/null 2>&1; then
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File ./stop.ps1 -Port "$PORT" || exit 1
  elif command -v lsof >/dev/null 2>&1; then
    echo "Stopping the iSigma server already running on port $PORT..."
    kill $(lsof -t -iTCP:"$PORT" -sTCP:LISTEN) 2>/dev/null || true
    sleep 2
  else
    echo "An iSigma server is already running on port $PORT. Stop it (Ctrl+C in its terminal), then run ./start.sh again."; exit 1
  fi
elif curl -s --max-time 3 -o /dev/null "http://127.0.0.1:$PORT/" 2>/dev/null; then
  echo "Port $PORT is used by another program. Start iSigma on another port: PORT=8001 ./start.sh"; exit 1
fi

echo "iSigma running: website http://localhost:$PORT  -  dashboard http://localhost:$PORT/login  (press Ctrl+C to stop)"
exec $VPY -m uvicorn isigma.main:app --app-dir backend --host 0.0.0.0 --port "$PORT"
