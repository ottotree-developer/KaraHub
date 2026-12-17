@echo off
rem SongHub Studio - one-click install. On a new PC this one file is enough: download it, double-click it.
rem   Next to a SongHub Studio copy: sets that copy up / repairs it.
rem   Anywhere else: downloads SongHub Studio into %USERPROFILE%\SongHubStudio (set SONGHUB_DIR for another
rem   folder) and sets it up. Then a "SongHub Studio" icon is on the Desktop and the app opens.
chcp 65001 >nul
cd /d "%~dp0"
if exist "%~dp0app\install.ps1" goto local
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; $s = (New-Object Net.WebClient).DownloadString('https://raw.githubusercontent.com/ottotree-developer/KaraHub/main/app/install.ps1'); Invoke-Expression $s"
exit /b 0

:local
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0app\install.ps1"
