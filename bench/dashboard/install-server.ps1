# Serves the benchmark dashboard to the local network, now and after every restart (run as administrator):
#   powershell -ExecutionPolicy Bypass -File bench\dashboard\install-server.ps1 [-Port 8088] [-Bench D:\KaraBench]
#   ... -Remove   takes the task and the firewall rule away again
# Makes a Windows Firewall rule for the port (computers on the same local subnet only, also when Windows calls
# the network "Public") and a scheduled task
# "KaraHub Benchmark Dashboard" that starts serve.py with the maker's Python when Windows starts.
# It runs as SYSTEM so it can read the KaraHub folder in any user profile; serve.py only answers two fixed paths.
param([int]$Port = 8088, [string]$Bench = '', [switch]$Remove)
$ErrorActionPreference = 'Stop'
$task = 'KaraHub Benchmark Dashboard'
$rule = "KaraHub Benchmark Dashboard (TCP $Port)"

Get-NetFirewallRule -DisplayName 'KaraHub Benchmark Dashboard*' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
if (Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue) {
    Stop-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $task -Confirm:$false
}
if ($Remove) { 'Removed.'; return }

$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$py = Join-Path $root 'engine\maker\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $py)) { throw "No Python at $py - run the SongHub Studio setup first." }
$serve = Join-Path $PSScriptRoot 'serve.py'
$args_ = "`"$serve`" --port $Port"
if ($Bench) { $args_ += " --bench `"$Bench`"" }

New-NetFirewallRule -DisplayName $rule -Direction Inbound -Protocol TCP -LocalPort $Port -Action Allow -Profile Any -RemoteAddress LocalSubnet | Out-Null
$action = New-ScheduledTaskAction -Execute $py -Argument $args_ -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -AtStartup
$principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger -Principal $principal -Settings $settings | Out-Null
Start-ScheduledTask -TaskName $task

$ips = Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' } | ForEach-Object IPAddress
'Dashboard running. Open it from another computer on this network:'
$ips | ForEach-Object { "  http://${_}:$Port/" }
