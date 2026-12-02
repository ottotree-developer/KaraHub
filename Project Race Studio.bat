@echo off
rem Project Race Studio - Project Race + PolyKara in one app. Double-click to open.
chcp 65001 >nul
cd /d "%~dp0"
if not exist "engine\maker\.venv\Scripts\pythonw.exe" (
  echo The Python of the video maker is missing: engine\maker\.venv  (run engine\maker\setup.ps1)
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0app\make_shortcut.ps1"
start "" "engine\maker\.venv\Scripts\pythonw.exe" "%~dp0app\studio.py"
