<#
.SYNOPSIS
  Installs OVPN Manager: checks Python, creates the .venv, installs
  dependencies, creates directories, initializes SQLite, and registers
  the Windows Task Scheduler jobs (unless -SkipSchedulerTasks).
.PARAMETER SkipSchedulerTasks
  Do not register Task Scheduler jobs during install (register later from
  the dashboard's Scheduler page or: .venv\Scripts\python.exe -m app.scheduler register-tasks).
#>
param([switch]$SkipSchedulerTasks)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
Set-Location $root
Write-Host "== OVPN Manager installer ==" -ForegroundColor Cyan
Write-Host "Project root: $root"

# 1. Python check
$pythonCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $pythonCmd) {
    throw "Python was not found on PATH. Install Python 3.12+ from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), then re-run INSTALL.ps1."
}
$verText = (& python --version) -join ''
if ($verText -notmatch 'Python (\d+)\.(\d+)') { throw "Could not determine Python version from: $verText" }
$major, $minor = [int]$Matches[1], [int]$Matches[2]
if ($major -lt 3 -or ($major -eq 3 -and $minor -lt 12)) {
    throw "Python 3.12+ is required, found $verText. Install from https://www.python.org/downloads/."
}
Write-Host "Python OK: $verText"

# 2. Directories
$dirs = @('app','sources\adapters','database\configurations','database\metadata\manifests',
          'database\backups','archive','logs','reports','scripts','tests','config','import_local')
foreach ($d in $dirs) { New-Item -ItemType Directory -Force -Path (Join-Path $root $d) | Out-Null }
Write-Host "Directories OK"

# 3. Virtual environment + dependencies
$venvPython = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $venvPython)) {
    Write-Host "Creating virtual environment (.venv)..."
    & python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Failed to create virtual environment." }
}
Write-Host "Installing dependencies (streamlit, requests, pytest)..."
& $venvPython -m pip install --upgrade pip | Out-Null
& $venvPython -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed. Check your internet connection and re-run INSTALL.ps1." }

# 4. Initialize SQLite + default settings (creates config/settings.json if missing)
& $venvPython -m app.database init
if ($LASTEXITCODE -ne 0) { throw "Database initialization failed." }
Write-Host "Database initialized: database\ovpn.db"

# 5. Windows Task Scheduler (incremental / daily / weekly, headless collector)
if ($SkipSchedulerTasks) {
    Write-Host "Skipping Task Scheduler registration (-SkipSchedulerTasks). Register later from the dashboard Scheduler page."
} else {
    Write-Host "Registering Windows Task Scheduler jobs..."
    & $venvPython -m app.scheduler register-tasks
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "Task registration reported problems. You can retry with: .venv\Scripts\python.exe -m app.scheduler register-tasks"
    }
}

Write-Host ""
Write-Host "Install complete." -ForegroundColor Green
Write-Host "Launch the dashboard with:  powershell -ExecutionPolicy Bypass -File .\START.ps1"
Write-Host "Then open the printed http://localhost:8501 address in your browser."
