@echo off
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
%PY% -c "import PyInstaller" 2>nul || set "PY=python"
echo Using: %PY%
call %PY% -m PyInstaller --noconfirm --clean --onefile --windowed --name OvpnAtlas --icon assets\app.ico --version-file version_info.txt launcher.py
copy /Y dist\OvpnAtlas.exe OvpnAtlas.exe
copy /Y dist\OvpnAtlas.exe OvpnManager.exe
echo.
echo Built: OvpnAtlas.exe  (double-click it; requires INSTALL.ps1 to have been run once for .venv)
pause
