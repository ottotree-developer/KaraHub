@echo off
rem Project Race Studio - Project Race + PolyKara in one app. Double-click to open.
chcp 65001 >nul
cd /d "%~dp0"
if not exist "race\.venv\Scripts\pythonw.exe" (
  echo The Python of Project Race is missing: race\.venv
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0make_shortcut.ps1"
start "" "race\.venv\Scripts\pythonw.exe" "%~dp0studio\studio.py"
