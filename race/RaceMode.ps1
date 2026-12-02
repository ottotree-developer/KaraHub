# Project Race - Race mode (Windows): makes every song folder dropped into Inbox, around the clock.
# Start it by double-clicking RaceMode.bat
$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
Set-Location -LiteralPath $PSScriptRoot
Write-Host ''
Write-Host '=============================================================='
Write-Host '  PROJECT RACE - RACE MODE'
Write-Host '  An up-to-date song database is the key success factor.'
Write-Host '=============================================================='
$py = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath '.setup_done') -or -not (Test-Path -LiteralPath $py)) {
    Write-Host ''
    Write-Host 'First run on this PC - setting things up (15-25 minutes)...'
    try { & (Join-Path $PSScriptRoot 'setup.ps1') }
    catch {
        Write-Host ("!! Setup did not finish: " + $_.Exception.Message) -ForegroundColor Red
        Read-Host 'Take a screenshot of this window, then press Enter to close'
        exit 1
    }
}
$hasKakasi = $true
try { & $py -c 'import pykakasi, boto3' 2>$null; if ($LASTEXITCODE -ne 0) { $hasKakasi = $false } } catch { $hasKakasi = $false }
if (-not $hasKakasi) { try { & $py -m pip install --quiet pykakasi boto3 } catch { } }
New-Item -ItemType Directory -Force -Path 'Inbox', 'Done' | Out-Null
try { Invoke-Item -LiteralPath (Join-Path $PSScriptRoot 'Inbox') } catch { }
Write-Host ''
Write-Host 'Keep this PC plugged in. Leave this window open.'
Write-Host 'The checklist is at: Done\Checklist.html'
$queue = Join-Path $PSScriptRoot 'race_queue.py'
while ($true) {
    & $py $queue
    if ($LASTEXITCODE -eq 0) { break }
    Write-Host "Race mode stopped unexpectedly (code $LASTEXITCODE). Restarting in 20 seconds..."
    Start-Sleep -Seconds 20
}
