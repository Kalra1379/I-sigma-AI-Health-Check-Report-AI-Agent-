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
echo "iSigma running on http://localhost:$PORT  (press Ctrl+C to stop)"
exec $VPY -m uvicorn isigma.main:app --app-dir backend --host 0.0.0.0 --port "$PORT"
