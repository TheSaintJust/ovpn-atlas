# Headless weekly full reconciliation (used by Windows Task Scheduler).
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { $python = 'python' }
& $python -m app.scheduler weekly
exit $LASTEXITCODE
