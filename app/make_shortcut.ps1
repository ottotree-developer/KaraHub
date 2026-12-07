# Puts a "SongHub Studio" icon on the Desktop (only this one; other Project Race icons are left alone).
# The app's old names were "Project Race Studio" and "KaraHub": those icons (made by this script) are taken away.
$root = Split-Path -Parent $PSScriptRoot            # repo root (this script lives in app\)
$desk = [Environment]::GetFolderPath('Desktop')
$lnkPath = Join-Path $desk 'SongHub Studio.lnk'
$target = Join-Path $root 'engine\maker\.venv\Scripts\pythonw.exe'
$script = Join-Path $root 'app\studio.py'
$icon = Join-Path $root 'app\branding\songhub.ico'
$ws = New-Object -ComObject WScript.Shell
foreach ($n in @('Project Race Studio.lnk', ('Kara' + 'Hub.lnk'))) {
    $oldName = Join-Path $desk $n
    if (Test-Path -LiteralPath $oldName) {
        try { if ($ws.CreateShortcut($oldName).Arguments -like ('*' + $script + '*')) { Remove-Item -LiteralPath $oldName -Force } } catch { }
    }
}
if (Test-Path -LiteralPath $lnkPath) {
    try {
        $old = $ws.CreateShortcut($lnkPath)
        if ($old.TargetPath -eq $target -and $old.Arguments -like ('*' + $script + '*') -and $old.IconLocation -like ($icon + '*')) { exit 0 }
    } catch { }
}
$lnk = $ws.CreateShortcut($lnkPath)
$lnk.TargetPath = $target
$lnk.Arguments = '"' + $script + '"'
$lnk.WorkingDirectory = $root
$lnk.IconLocation = $icon + ',0'
$lnk.Description = 'SongHub Studio (Project Race + PolyKara)'
$lnk.Save()
Write-Host 'A "SongHub Studio" icon is now on the Desktop.'
