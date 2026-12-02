# Puts a "Project Race Studio" icon on the Desktop (only this one; other Project Race icons are left alone).
$here = $PSScriptRoot
$desk = [Environment]::GetFolderPath('Desktop')
$lnkPath = Join-Path $desk 'Project Race Studio.lnk'
$target = Join-Path $here 'race\.venv\Scripts\pythonw.exe'
$script = Join-Path $here 'studio\studio.py'
$ws = New-Object -ComObject WScript.Shell
if (Test-Path -LiteralPath $lnkPath) {
    try {
        $old = $ws.CreateShortcut($lnkPath)
        if ($old.TargetPath -eq $target -and $old.Arguments -like ('*' + $script + '*')) { exit 0 }
    } catch { }
}
$lnk = $ws.CreateShortcut($lnkPath)
$lnk.TargetPath = $target
$lnk.Arguments = '"' + $script + '"'
$lnk.WorkingDirectory = $here
$lnk.IconLocation = (Join-Path $here 'race\branding\project_race.ico')
$lnk.Description = 'Project Race Studio (Project Race + PolyKara)'
$lnk.Save()
Write-Host 'A "Project Race Studio" icon is now on the Desktop.'
