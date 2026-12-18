# SongHub Studio's video maker - setup for Windows. The first time takes 15-25 minutes and downloads about 3 GB.
# Run by app\install.ps1 (install.cmd / SongHub Studio.bat / the app itself) the first time and whenever this
# file changes; safe to run again: an existing .venv is kept and only what is missing is installed.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Set-Location -LiteralPath $PSScriptRoot

function Test-Native {
    # exit code 0? (stderr ignored: Windows PowerShell would stop on it)
    param([string]$Exe, [string[]]$Arguments)
    $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try { & $Exe @Arguments 2>$null | Out-Null; return ($LASTEXITCODE -eq 0) } catch { return $false }
    finally { $ErrorActionPreference = $old }
}
function Run-Native {
    param([string]$Exe, [string[]]$Arguments, [string]$What)
    # only the exit code counts: progress bars on stderr (model downloads) must not stop setup
    $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try { & $Exe @Arguments } finally { $ErrorActionPreference = $old }
    if ($LASTEXITCODE -ne 0) { throw "$What failed (exit code $LASTEXITCODE)." }
}

Write-Host '== SongHub Studio: Python and AI tools =='
Write-Host 'Keep the PC plugged in and online.'
Remove-Item -LiteralPath '.setup_done' -ErrorAction SilentlyContinue
Get-ChildItem -LiteralPath $PSScriptRoot -File | Unblock-File -ErrorAction SilentlyContinue

# --- checks -------------------------------------------------------------------
if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64') {
    throw 'Project Race needs a 64-bit Intel or AMD Windows PC. Windows on ARM is not supported yet.'
}
$free = [math]::Floor((Get-Item -LiteralPath $PSScriptRoot).PSDrive.Free / 1GB)
if ($free -lt 8) { throw "Only $free GB free on this drive. Setup needs about 8 GB. Free some space and run again." }
$winget = Get-Command winget -ErrorAction SilentlyContinue
if (-not $winget) {
    $wa = Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\winget.exe'
    if (Test-Path -LiteralPath $wa) { $winget = $wa }
}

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
# (only needed to make the Python environment: a PC that has one keeps using it)
function Get-Python {
$py = Find-Python
if (-not $py -and $winget) {
    Write-Host '-> Installing Python 3.11'
    try { & $winget install -e --id Python.Python.3.11 --scope user --accept-package-agreements --accept-source-agreements | Out-Host } catch { }
    $py = Find-Python
}
if (-not $py) {
    # no winget (or it failed): python.org's own installer, for this user only, quietly
    Write-Host '-> Installing Python 3.11 (python.org)'
    $pyi = Join-Path $env:TEMP 'python-3.11.9-amd64.exe'
    Invoke-WebRequest -UseBasicParsing -OutFile $pyi -Uri 'https://www.python.org/ftp/python/3.11.9/python-3.11.9-amd64.exe'
    $p = Start-Process -FilePath $pyi -ArgumentList '/quiet', 'InstallAllUsers=0', 'PrependPath=0', 'Include_test=0' -Wait -PassThru
    Remove-Item -LiteralPath $pyi -ErrorAction SilentlyContinue
    $py = Find-Python
    if (-not $py) { throw "Python 3.11 did not install (installer exit code $($p.ExitCode)). Take a screenshot of this window and ask for help." }
}
Write-Host "   Python: $py"
return $py
}

# --- ffmpeg (full build, which can draw lyrics) ----------------------------------
function Test-FFmpeg([string]$f) {
    if (-not $f -or -not (Test-Path -LiteralPath $f)) { return $false }
    try { $filters = & $f -hide_banner -filters 2>$null | Out-String } catch { return $false }
    return ($filters -match ' subtitles ')
}
function Find-FFmpeg {
    $cands = @()
    $last = Join-Path $PSScriptRoot '.ffmpeg_path'
    if (Test-Path -LiteralPath $last) { $cands += [IO.File]::ReadAllText($last).Trim() }
    $own = Join-Path $PSScriptRoot 'ffmpeg'
    if (Test-Path -LiteralPath $own) {
        $cands += Get-ChildItem -LiteralPath $own -Recurse -Filter 'ffmpeg.exe' -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName }
    }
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
if (-not $ff -and $winget) {
    Write-Host '-> Installing ffmpeg'
    try { & $winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements | Out-Host } catch { }
    $ff = Find-FFmpeg
}
if (-not $ff) {
    # no winget (or it failed): gyan.dev's build (it can draw lyrics) into engine\maker\ffmpeg
    Write-Host '-> Downloading ffmpeg (gyan.dev)'
    $fz = Join-Path $env:TEMP 'ffmpeg-release-essentials.zip'
    Invoke-WebRequest -UseBasicParsing -OutFile $fz -Uri 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip'
    $own = Join-Path $PSScriptRoot 'ffmpeg'
    if (Test-Path -LiteralPath $own) { Remove-Item -LiteralPath $own -Recurse -Force }
    Expand-Archive -LiteralPath $fz -DestinationPath $own
    Remove-Item -LiteralPath $fz -ErrorAction SilentlyContinue
    $ff = Find-FFmpeg
    if (-not $ff) { throw 'Could not get an ffmpeg that can draw lyrics. Take a screenshot of this window and ask for help.' }
}
[IO.File]::WriteAllText((Join-Path $PSScriptRoot '.ffmpeg_path'), $ff)
Write-Host "   ffmpeg: $ff"

# --- Python environment and AI tools -----------------------------------------
$vpy = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$venvOk = $false
if (Test-Path -LiteralPath $vpy) { $venvOk = Test-Native $vpy @('-c', 'import sys') }
if ($venvOk) {
    Write-Host '-> Python environment already here: adding what is missing'
} else {
    $py = Get-Python
    Write-Host '-> Creating the Python environment'
    if (Test-Path -LiteralPath '.venv') { Remove-Item -LiteralPath '.venv' -Recurse -Force }
    Run-Native $py @('-m', 'venv', '.venv') 'Creating the Python environment'
}
Run-Native $vpy @('-m', 'pip', 'install', '--quiet', '--upgrade', 'pip') 'Updating pip'
# NVIDIA RTX 50 cards (Blackwell, compute capability 12) need PyTorch 2.7 built for CUDA 12.8; the 2.5.1 / CUDA 12.1
# build has no code for them ("no kernel image is available"). Other PCs keep 2.5.1.
$smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
$cap = 0
if ($smi) {
    try { $cap = [double]::Parse((& $smi.Source --query-gpu=compute_cap --format=csv,noheader 2>$null | Select-Object -First 1).Trim(), [Globalization.CultureInfo]::InvariantCulture) } catch { $cap = 0 }
}
if ($cap -ge 12) { $torchVer = '2.7.1'; $cudaIndex = 'https://download.pytorch.org/whl/cu128' }
else { $torchVer = '2.5.1'; $cudaIndex = 'https://download.pytorch.org/whl/cu121' }
Write-Host '-> Installing the AI tools (large download, several minutes)'
Run-Native $vpy @('-m', 'pip', 'install', "torch==$torchVer", "torchaudio==$torchVer", 'demucs==4.0.1', 'soundfile',
                  'pypinyin', 'unidecode', 'fonttools', 'pykakasi', 'boto3', 'openai-whisper', 'stable-ts',
                  'pythainlp', 'python-crfsuite', 'opencc-python-reimplemented', 'jieba', 'ToJyutping',
                  'pywebview') 'Installing the AI tools'
# NVIDIA graphics card: the GPU build of the AI library makes every song about 10x faster
# (only when the card cannot run it yet: a GPU version that works is not downloaded again)
# (no double quotes inside: Windows PowerShell 5 passes them to python broken)
$gpuTest = "import sys, torch; sys.exit(0 if torch.cuda.is_available() and (torch.ones(2, device='cuda') * 2).sum().item() == 4 else 1)"
$gpuOk = $false
if ($smi) { $gpuOk = Test-Native $vpy @('-c', $gpuTest) }
if ($smi -and -not $gpuOk) {
    Write-Host "-> NVIDIA graphics card found: installing the GPU version $torchVer (another large download)"
    Run-Native $vpy @('-m', 'pip', 'install', '--no-cache-dir', "torch==$torchVer", "torchaudio==$torchVer", '--index-url',
                      $cudaIndex, '--force-reinstall', '--no-deps') 'Installing the GPU version'
    if (Test-Native $vpy @('-c', $gpuTest)) { Write-Host '   graphics card OK' }
    else { Write-Host '   (the graphics card still cannot be used: songs are made on the processor, slower)' }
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
Run-Native $vpy @('-c', "import torch, torchaudio, demucs, soundfile, pypinyin, unidecode, fontTools, pykakasi, boto3, webview; print('   AI tools OK')") 'Self-test'
if (Test-FFmpeg $ff) { Write-Host '   ffmpeg OK' }

# the date, and which setup.ps1 made it (app\install.ps1 and the app run setup again when this file changes)
$me = (Get-FileHash -Algorithm SHA256 -LiteralPath $PSCommandPath).Hash.ToLower()
[IO.File]::WriteAllText((Join-Path $PSScriptRoot '.setup_done'), (Get-Date).ToString('s') + "`r`n" + $me)
Write-Host ''
Write-Host '== Setup complete. =='
