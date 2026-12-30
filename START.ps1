<#
.SYNOPSIS
  Launches the OVPN Manager dashboard (Streamlit on this PC only).
.PARAMETER Port
  Local port for the dashboard (default 8501).
#>
param([int]$Port = 8501)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
Set-Location $root
# Suppress Streamlit's first-run email/usagestats prompt so the server starts
# immediately and non-interactively (no account/telemetry involved).
$env:STREAMLIT_BROWSER_GATHER_USAGE_STATS = 'false'
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    $pythonCmd = Get-Command python -ErrorAction SilentlyContinue
    if (-not $pythonCmd) { throw "Python not found. Run INSTALL.ps1 first." }
    Write-Warning ".venv not found - using system Python. If Streamlit is missing, run INSTALL.ps1."
    $python = $pythonCmd.Source
}
& $python -c "import streamlit" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw "Streamlit is not installed for this Python. Run INSTALL.ps1 first (it creates .venv and installs requirements)."
}
Write-Host "Starting OVPN Manager dashboard on http://127.0.0.1:$Port (Ctrl+C to stop)..."
Write-Host "Open that address in your browser."
# --server.headless true: skips Streamlit's first-run email prompt so the
# dashboard starts immediately and can also run non-interactively.
& $python -m streamlit run app\main.py --server.port $Port --server.address 127.0.0.1 --server.headless true
exit $LASTEXITCODE
