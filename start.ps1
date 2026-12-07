# Windows: first run creates the virtual environment and installs everything.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path ".venv")) {
  python -m venv .venv
  .\.venv\Scripts\python -m pip install -r backend\requirements.txt
  .\.venv\Scripts\python -m playwright install chromium
}
if (-not (Test-Path ".env")) { Copy-Item .env.example .env }
Write-Host "iSigma running on http://localhost:8000"
.\.venv\Scripts\python -m uvicorn isigma.main:app --app-dir backend --host 0.0.0.0 --port 8000
