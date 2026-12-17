# SongHub Studio - one-click install and repair for Windows.
#
#   New PC:          double-click install.cmd (the one file is enough), or paste into PowerShell:
#                      irm https://raw.githubusercontent.com/ottotree-developer/KaraHub/main/app/install.ps1 | iex
#   Installed copy:  SongHub Studio.bat / the Desktop icon run this by themselves when something is missing.
#
# Safe to run again: only what is missing or out of date is done, then SongHub Studio opens.
#   1. the program files (downloaded from GitHub when this runs on its own; into %USERPROFILE%\SongHubStudio,
#      or C:\SongHubStudio when the user folder's name is not plain letters; SONGHUB_DIR picks another folder)
#   2. the subtitle-editor engine (polykara-cli.exe, from the KaraHub release "engine"; when it is not there
#      yet the rest is still set up and the run stops at the end)
#   3. Microsoft WebView2 (the window; already on Windows 11)
#   4. Python, ffmpeg and the AI tools (engine\maker\setup.ps1; again whenever setup.ps1 changes)
#   5. the Desktop icon, then the app opens
# Kept plain ASCII on purpose: it is also run through "irm | iex".

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try { Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force } catch { }
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

function Install-SongHub([string]$ScriptDir) {
    $repo = 'ottotree-developer/KaraHub'
    $branch = if ($env:SONGHUB_BRANCH) { $env:SONGHUB_BRANCH } else { 'main' }
    $ua = @{ 'User-Agent' = 'SongHubStudio-installer' }

    Write-Host '== SongHub Studio setup =='
    if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64') {
        throw 'SongHub Studio needs a 64-bit Intel or AMD Windows PC.'
    }

    # --- 1. the program files ---------------------------------------------------------------
    $root = $null
    if ($ScriptDir -and (Test-Path -LiteralPath (Join-Path $ScriptDir 'studio.py'))) {
        $root = Split-Path -Parent $ScriptDir                 # this script is app\install.ps1 of a copy
    }
    if (-not $root) {
        $root = $env:SONGHUB_DIR
        if (-not $root) {
            $root = Join-Path $env:USERPROFILE 'SongHubStudio'
            if ($root -match '[^A-Za-z0-9_:\\. -]') { $root = 'C:\SongHubStudio' }
        }
        if (Test-Path -LiteralPath (Join-Path $root 'app\studio.py')) {
            Write-Host "   Already in $root - checking it."
        } else {
            Write-Host "-> Downloading SongHub Studio into $root"
            $sha = (Invoke-RestMethod -Headers $ua "https://api.github.com/repos/$repo/commits/$branch").sha
            $tmp = Join-Path $env:TEMP ('songhub-' + $sha.Substring(0, 10))
            $zip = "$tmp.zip"
            Invoke-WebRequest -UseBasicParsing -Headers $ua -OutFile $zip "https://codeload.github.com/$repo/zip/$sha"
            if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force }
            Expand-Archive -LiteralPath $zip -DestinationPath $tmp
            $top = (Get-ChildItem -LiteralPath $tmp -Directory | Select-Object -First 1).FullName
            New-Item -ItemType Directory -Force -Path $root | Out-Null
            $files = New-Object System.Collections.Generic.List[string]
            foreach ($f in Get-ChildItem -LiteralPath $top -Recurse -File -Force) {
                $rel = $f.FullName.Substring($top.Length + 1)
                $dst = Join-Path $root $rel
                New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dst) | Out-Null
                Copy-Item -LiteralPath $f.FullName -Destination $dst -Force
                $files.Add(($rel -replace '\\', '/'))
            }
            # the app's own updater (app\update.py) carries on from this version
            [IO.File]::WriteAllText((Join-Path $root 'app\.version'), $sha)
            [IO.File]::WriteAllText((Join-Path $root 'app\.update-files.json'), (ConvertTo-Json -InputObject $files.ToArray() -Compress))
            Remove-Item -LiteralPath $zip, $tmp -Recurse -Force -ErrorAction SilentlyContinue
            Write-Host "   $($files.Count) files"
        }
    }
    Set-Location -LiteralPath $root
    $maker = Join-Path $root 'engine\maker'
    $editor = Join-Path $root 'engine\editor'
    $pythonw = Join-Path $maker '.venv\Scripts\pythonw.exe'

    # the app asked for this run: let its window close first (setup may replace its Python)
    if ($env:SONGHUB_WAIT_PID) {
        Wait-Process -Id ([int]$env:SONGHUB_WAIT_PID) -Timeout 30 -ErrorAction SilentlyContinue
    }

    # --- 2. the subtitle-editor engine (nothing opens without it; when GitHub does not have it yet,
    #        the rest is still set up and the run stops at the end) ------------------------------
    $exe = Join-Path $editor 'polykara-cli.exe'
    $noEngine = $false
    if (-not (Test-Path -LiteralPath $exe)) {
        Write-Host '-> Downloading the subtitle-editor engine'
        $asset = $null
        try {
            $rel = Invoke-RestMethod -Headers $ua "https://api.github.com/repos/$repo/releases/tags/engine"
            $asset = $rel.assets | Where-Object { $_.name -eq 'polykara-cli.exe' } | Select-Object -First 1
        } catch { }
        if ($asset) {
            Invoke-WebRequest -UseBasicParsing -Headers $ua -OutFile "$exe.new" $asset.browser_download_url
            Move-Item -LiteralPath "$exe.new" -Destination $exe -Force
            [IO.File]::WriteAllText((Join-Path $editor '.engine-version'), [string]$asset.id)
        } else {
            $noEngine = $true
            Write-Host '   not on GitHub yet - setting up the rest first' -ForegroundColor Yellow
        }
    }
    if (-not $noEngine) { Write-Host '   editor engine OK' }

    # --- 3. WebView2 (the window) ---------------------------------------------------------
    $wvKey = '\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
    $wv = @("HKLM:\SOFTWARE\WOW6432Node$wvKey", "HKLM:\SOFTWARE$wvKey", "HKCU:\Software$wvKey") |
        ForEach-Object { (Get-ItemProperty -LiteralPath $_ -ErrorAction SilentlyContinue).pv } |
        Where-Object { $_ -and $_ -ne '0.0.0.0' } | Select-Object -First 1
    if (-not $wv) {
        Write-Host '-> Installing Microsoft WebView2'
        $wvSetup = Join-Path $env:TEMP 'MicrosoftEdgeWebview2Setup.exe'
        Invoke-WebRequest -UseBasicParsing -OutFile $wvSetup 'https://go.microsoft.com/fwlink/p/?LinkId=2124703'
        Start-Process -FilePath $wvSetup -ArgumentList '/silent', '/install' -Wait
        Remove-Item -LiteralPath $wvSetup -ErrorAction SilentlyContinue
    }
    Write-Host '   WebView2 OK'

    # --- 4. Python, ffmpeg and the AI tools ------------------------------------------------
    $setup = Join-Path $maker 'setup.ps1'
    $want = (Get-FileHash -Algorithm SHA256 -LiteralPath $setup).Hash.ToLower()
    $doneFile = Join-Path $maker '.setup_done'
    $have = if (Test-Path -LiteralPath $doneFile) { [IO.File]::ReadAllText($doneFile).ToLower() } else { '' }
    if (-not (Test-Path -LiteralPath $pythonw) -or -not $have.Contains($want)) {
        & $setup
        Set-Location -LiteralPath $root
    }
    Write-Host '   Python and AI tools OK'

    # --- 5. the Desktop icon, then open ----------------------------------------------------
    & (Join-Path $root 'app\make_shortcut.ps1')
    if ($noEngine) {
        throw 'Everything is set up except the subtitle-editor engine (polykara-cli.exe), which is not on GitHub yet. Ask the developer to publish it (README: "Publishing the editor engine"), then open SongHub Studio again.'
    }
    if ($env:SONGHUB_NO_START -ne '1') {
        Write-Host '-> Opening SongHub Studio'
        Start-Process -FilePath $pythonw -ArgumentList ('"' + (Join-Path $root 'app\studio.py') + '"') -WorkingDirectory $root
    }
    Write-Host ''
    Write-Host "== Done. SongHub Studio is in $root; open it from the SongHub Studio icon on the Desktop. =="
}

try {
    Install-SongHub $PSScriptRoot
    Start-Sleep -Seconds 3
} catch {
    Write-Host ''
    Write-Host "SETUP STOPPED: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host 'Take a screenshot of this window and send it to the developer.'
    if ($env:SONGHUB_NO_PAUSE -ne '1') { Read-Host 'Press Enter to close' | Out-Null }
}
