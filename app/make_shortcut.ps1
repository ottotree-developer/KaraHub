# Puts a "KaraHub" icon on the Desktop (only this one; other Project Race icons are left alone).
# The app's old name was "Project Race Studio": that icon (made by this script) is taken away.
$root = Split-Path -Parent $PSScriptRoot            # repo root (this script lives in app\)
$desk = [Environment]::GetFolderPath('Desktop')
$lnkPath = Join-Path $desk 'KaraHub.lnk'
$target = Join-Path $root 'engine\maker\.venv\Scripts\pythonw.exe'
$script = Join-Path $root 'app\studio.py'
$ws = New-Object -ComObject WScript.Shell
$oldName = Join-Path $desk 'Project Race Studio.lnk'
if (Test-Path -LiteralPath $oldName) {
    try { if ($ws.CreateShortcut($oldName).Arguments -like ('*' + $script + '*')) { Remove-Item -LiteralPath $oldName -Force } } catch { }
}
if (Test-Path -LiteralPath $lnkPath) {
    try {
        $old = $ws.CreateShortcut($lnkPath)
        if ($old.TargetPath -eq $target -and $old.Arguments -like ('*' + $script + '*')) { exit 0 }
    } catch { }
}
$lnk = $ws.CreateShortcut($lnkPath)
$lnk.TargetPath = $target
$lnk.Arguments = '"' + $script + '"'
$lnk.WorkingDirectory = $root
$lnk.IconLocation = (Join-Path $root 'app\branding\project_race.ico')
$lnk.Description = 'KaraHub (Project Race + PolyKara)'
$lnk.Save()
Write-Host 'A "KaraHub" icon is now on the Desktop.'
