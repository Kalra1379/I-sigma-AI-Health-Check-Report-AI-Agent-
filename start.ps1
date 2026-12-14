# Windows: first run creates the virtual environment and installs everything.
# If an older iSigma is still running (e.g. in another terminal), it is stopped first so the new version starts.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$Port = if ($env:PORT) { [int]$env:PORT } else { 8000 }
if (-not (Test-Path ".venv")) {
  python -m venv .venv
  .\.venv\Scripts\python -m pip install -r backend\requirements.txt
  .\.venv\Scripts\python -m playwright install chromium
}
if (-not (Test-Path ".env")) { Copy-Item .env.example .env }
& "$PSScriptRoot\stop.ps1" -Port $Port
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "iSigma running: website http://localhost:$Port  -  dashboard http://localhost:$Port/login  (press Ctrl+C to stop)"
.\.venv\Scripts\python -m uvicorn isigma.main:app --app-dir backend --host 0.0.0.0 --port $Port
