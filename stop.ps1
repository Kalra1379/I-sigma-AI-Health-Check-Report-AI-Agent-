# Stops an iSigma server that is still running on this computer (for example in a terminal left open),
# so a new start can use the port. Only stops it when the port answers as iSigma; other programs are left alone.
# Usage: .\stop.ps1            (port 8000)
#        .\stop.ps1 -Port 8001
param([int]$Port = 8000)
$conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $conn) { exit 0 }
$health = $null
try { $health = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/health" -TimeoutSec 4 } catch {}
if (-not ($health -and $health.version)) {
  Write-Host "Port $Port is used by another program (process $($conn.OwningProcess)), not iSigma. Start iSigma on another port: `$env:PORT=8001; .\start.ps1"
  exit 2
}
$target = $conn.OwningProcess
$ids = @($target)
# uvicorn started from the virtual environment runs as a child of the venv's python launcher: stop both
$proc = Get-CimInstance Win32_Process -Filter "ProcessId=$target" -ErrorAction SilentlyContinue
if ($proc) {
  $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$($proc.ParentProcessId)" -ErrorAction SilentlyContinue
  if ($parent -and $parent.CommandLine -match 'uvicorn\s+isigma') { $ids += $parent.ProcessId }
}
Write-Host "Stopping the iSigma server already running on port $Port (version $($health.version), process $($ids -join ', '))..."
foreach ($id in $ids) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }
for ($i = 0; $i -lt 20; $i++) {
  if (-not (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)) { Write-Host "Stopped."; exit 0 }
  Start-Sleep -Milliseconds 500
}
Write-Host "Could not stop it. Close the other terminal running iSigma, then try again."
exit 1
