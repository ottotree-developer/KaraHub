# Project Race - one-time setup for Windows. Takes 15-25 minutes and downloads about 3 GB.
# Run by ProjectRace.bat automatically the first time; safe to run again.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Set-Location -LiteralPath $PSScriptRoot

function Run-Native {
    param([string]$Exe, [string[]]$Arguments, [string]$What)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$What failed (exit code $LASTEXITCODE)." }
}

Write-Host '== Project Race setup (Windows) =='
Write-Host 'This runs once. Keep the PC plugged in and online.'
Remove-Item -LiteralPath '.setup_done' -ErrorAction SilentlyContinue
Get-ChildItem -LiteralPath $PSScriptRoot -File | Unblock-File -ErrorAction SilentlyContinue

# --- checks -------------------------------------------------------------------
if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64') {
    throw 'Project Race needs a 64-bit Intel or AMD Windows PC. Windows on ARM is not supported yet.'
}
$free = [math]::Floor((Get-Item -LiteralPath $PSScriptRoot).PSDrive.Free / 1GB)
if ($free -lt 8) { throw "Only $free GB free on this drive. Setup needs about 8 GB. Free some space and run again." }
$winget = Get-Command winget -ErrorAction SilentlyContinue

# --- Python 3.11 ---------------------------------------------------------------
function Find-Python {
    $cands = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python311\python.exe'),
        (Join-Path $env:ProgramFiles 'Python311\python.exe')
    )
    foreach ($c in $cands) { if (Test-Path -LiteralPath $c) { return $c } }
    $pyl = Get-Command py -ErrorAction SilentlyContinue
    if ($pyl) {
        try {
            $p = & $pyl.Source -3.11 -c 'import sys; print(sys.executable)' 2>$null
            if ($LASTEXITCODE -eq 0 -and $p -and (Test-Path -LiteralPath $p.Trim())) { return $p.Trim() }
        } catch { }
    }
    return $null
}
$py = Find-Python
if (-not $py) {
    if (-not $winget) { throw 'Install Python 3.11 from python.org (tick "Add to PATH"), then run Project Race again.' }
    Write-Host '-> Installing Python 3.11'
    & winget install -e --id Python.Python.3.11 --scope user --accept-package-agreements --accept-source-agreements
    $py = Find-Python
    if (-not $py) { throw 'Python 3.11 did not install. Take a screenshot of this window and ask for help.' }
}
Write-Host "   Python: $py"

# --- ffmpeg (full build, which can draw lyrics) ----------------------------------
function Test-FFmpeg([string]$f) {
    if (-not $f -or -not (Test-Path -LiteralPath $f)) { return $false }
    try { $filters = & $f -hide_banner -filters 2>$null | Out-String } catch { return $false }
    return ($filters -match ' subtitles ')
}
function Find-FFmpeg {
    $cands = @()
    $cmd = Get-Command ffmpeg -ErrorAction SilentlyContinue
    if ($cmd) { $cands += $cmd.Source }
    $pkgs = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages'
    if (Test-Path -LiteralPath $pkgs) {
        $cands += Get-ChildItem -LiteralPath $pkgs -Directory -Filter 'Gyan.FFmpeg*' -ErrorAction SilentlyContinue |
            ForEach-Object { Get-ChildItem -LiteralPath $_.FullName -Recurse -Filter 'ffmpeg.exe' -ErrorAction SilentlyContinue } |
            ForEach-Object { $_.FullName }
    }
    foreach ($c in $cands) { if (Test-FFmpeg $c) { return $c } }
    return $null
}
$ff = Find-FFmpeg
if (-not $ff) {
    if (-not $winget) { throw 'Install the "full" ffmpeg build from gyan.dev, then run Project Race again.' }
    Write-Host '-> Installing ffmpeg'
    & winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements
    $ff = Find-FFmpeg
    if (-not $ff) { throw 'Could not get an ffmpeg that can draw lyrics. Take a screenshot of this window and ask for help.' }
}
[IO.File]::WriteAllText((Join-Path $PSScriptRoot '.ffmpeg_path'), $ff)
Write-Host "   ffmpeg: $ff"

# --- Python environment and AI tools -----------------------------------------
Write-Host '-> Creating the Python environment'
if (Test-Path -LiteralPath '.venv') { Remove-Item -LiteralPath '.venv' -Recurse -Force }
Run-Native $py @('-m', 'venv', '.venv') 'Creating the Python environment'
$vpy = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
Run-Native $vpy @('-m', 'pip', 'install', '--quiet', '--upgrade', 'pip') 'Updating pip'
Write-Host '-> Installing the AI tools (large download, several minutes)'
Run-Native $vpy @('-m', 'pip', 'install', 'torch==2.5.1', 'torchaudio==2.5.1', 'demucs==4.0.1', 'soundfile',
                  'pypinyin', 'unidecode', 'fonttools', 'pykakasi', 'boto3', 'openai-whisper',
                  'pythainlp', 'python-crfsuite', 'opencc-python-reimplemented', 'jieba', 'ToJyutping') 'Installing the AI tools'
# NVIDIA graphics card: the GPU build of the AI library makes every song about 10x faster
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    Write-Host '-> NVIDIA graphics card found: installing the GPU version (another large download)'
    Run-Native $vpy @('-m', 'pip', 'install', 'torch==2.5.1', 'torchaudio==2.5.1', '--index-url',
                      'https://download.pytorch.org/whl/cu121', '--force-reinstall', '--no-deps') 'Installing the GPU version'
}

Write-Host '-> Downloading the lyric font'
New-Item -ItemType Directory -Force -Path 'fonts' | Out-Null
$font = Join-Path $PSScriptRoot 'fonts\NotoSansCJKsc-Black.otf'
if (-not (Test-Path -LiteralPath $font)) {
    try {
        Invoke-WebRequest -UseBasicParsing -OutFile $font `
            -Uri 'https://github.com/notofonts/noto-cjk/raw/main/Sans/OTF/SimplifiedChinese/NotoSansCJKsc-Black.otf'
    } catch {
        Remove-Item -LiteralPath $font -ErrorAction SilentlyContinue
        Write-Host '   (download failed - the built-in Windows Chinese font will be used)'
    }
}

Write-Host '-> Downloading the AI models'
Run-Native $vpy @('-c', 'import torchaudio; torchaudio.pipelines.MMS_FA.get_model(with_star=True)') 'Downloading the lyric-matching model'
Run-Native $vpy @('-c', 'import whisper; whisper.load_model(''medium'', device=''cpu'')') 'Downloading the listening model'
Run-Native $vpy @('-c', "from demucs.pretrained import get_model; get_model('htdemucs')") 'Downloading the vocal-separation model'

Write-Host '-> Checking everything is in place'
Run-Native $vpy @('-c', "import torch, torchaudio, demucs, soundfile, pypinyin, unidecode, fontTools, pykakasi, boto3; print('   AI tools OK')") 'Self-test'
if (Test-FFmpeg $ff) { Write-Host '   ffmpeg OK' }

[IO.File]::WriteAllText((Join-Path $PSScriptRoot '.setup_done'), (Get-Date).ToString('s'))
Write-Host ''
Write-Host '== Setup complete. =='
