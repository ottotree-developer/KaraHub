# SongHub Studio in a browser for the other computers on this network (run as administrator):
#   powershell -ExecutionPolicy Bypass -File app\install-web.ps1 [-Port 8088] [-Password <new password>]
#   ... -Remove   takes it away again (the task and the firewall rule; app\web.json and the uploads stay)
# Then open http://<this PC>:8088/ on another computer and sign in. /bench/ is the benchmark.
#
# Makes app\web.json with a password (a new random one the first time, or -Password), a firewall rule for the
# port (computers on the same local subnet only, also when Windows calls the network "Public"), and a scheduled
# task "SongHub Studio Web" that starts app\web.py when Windows starts. The task runs as SYSTEM so it runs with
# nobody signed in; race.py still works in the profile that holds this KaraHub folder (-HomeDir).
param([int]$Port = 8088, [string]$Password = '', [string]$HomeDir = '', [switch]$Remove)
$ErrorActionPreference = 'Stop'
$task = 'SongHub Studio Web'
$app = $PSScriptRoot
$root = Split-Path -Parent $app

# the benchmark-only server this replaces (bench\dashboard\install-server.ps1)
foreach ($t in 'KaraHub Benchmark Dashboard', $task) {
    if (Get-ScheduledTask -TaskName $t -ErrorAction SilentlyContinue) {
        Stop-ScheduledTask -TaskName $t -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName $t -Confirm:$false
    }
}
Get-NetFirewallRule -DisplayName 'KaraHub Benchmark Dashboard*' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
Get-NetFirewallRule -DisplayName 'SongHub Studio Web*' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
if ($Remove) { 'Removed.'; return }

$py = Join-Path $root 'engine\maker\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $py)) { throw "No Python at $py - run the SongHub Studio setup first." }
if (-not (Test-Path -LiteralPath (Join-Path $root 'engine\editor\polykara-cli.exe'))) { throw 'The editor engine (polykara-cli.exe) is missing.' }
if (-not $HomeDir) {
    $HomeDir = if ($root -match '^([A-Za-z]:\\Users\\[^\\]+)\\') { $Matches[1] } else { $env:USERPROFILE }
}

$conf = Join-Path $app 'web.json'
$c = if (Test-Path -LiteralPath $conf) { Get-Content -LiteralPath $conf -Raw | ConvertFrom-Json } else { $null }
$newPw = $false
if ($Password) { $pw = $Password; $newPw = $true }
elseif ($c -and $c.password) { $pw = $c.password }
else {
    $chars = 'abcdefghjkmnpqrstuvwxyz23456789'
    $pw = -join (1..10 | ForEach-Object { $chars[(Get-Random -Maximum $chars.Length)] })
    $newPw = $true
}
$secret = if ($c -and $c.secret -and -not $newPw) { $c.secret } else { -join (1..32 | ForEach-Object { '{0:x2}' -f (Get-Random -Maximum 256) }) }
[IO.File]::WriteAllText($conf, (@{ password = $pw; secret = $secret } | ConvertTo-Json))
# only administrators and SYSTEM may read the password file
icacls $conf /inheritance:r /grant:r '*S-1-5-32-544:F' '*S-1-5-18:F' | Out-Null

New-NetFirewallRule -DisplayName "SongHub Studio Web (TCP $Port)" -Direction Inbound -Protocol TCP -LocalPort $Port -Action Allow -Profile Any -RemoteAddress LocalSubnet | Out-Null
$action = New-ScheduledTaskAction -Execute $py -Argument ("`"$app\web.py`" --port $Port --home `"$HomeDir`"") -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -AtStartup
$principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger -Principal $principal -Settings $settings | Out-Null
Start-ScheduledTask -TaskName $task

$ips = Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' } | ForEach-Object IPAddress
'SongHub Studio Web is running. On another computer on this network open:'
$ips | ForEach-Object { "  http://${_}:$Port/        (benchmark: http://${_}:$Port/bench/)" }
if ($newPw) { "Password: $pw" } else { 'Password: unchanged (in app\web.json; -Password sets a new one)' }
