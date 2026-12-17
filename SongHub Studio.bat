@echo off
rem SongHub Studio - Project Race + PolyKara in one app. Double-click to open.
rem The first time (or when a part is missing) it sets everything up by itself: the editor engine, WebView2,
rem Python, ffmpeg and the AI tools (15-25 minutes, about 3 GB), then the Desktop icon. See app\install.ps1.
chcp 65001 >nul
cd /d "%~dp0"
if not exist "engine\maker\.venv\Scripts\pythonw.exe" goto setup
if not exist "engine\editor\polykara-cli.exe" goto setup
if not exist "engine\maker\.setup_done" goto setup
rem the app checks the rest itself (an update that needs setup again, the Desktop icon)
start "" "engine\maker\.venv\Scripts\pythonw.exe" "%~dp0app\studio.py"
exit /b 0

:setup
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0app\install.ps1"
