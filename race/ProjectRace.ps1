# Project Race - turns a music video + its lyrics into a KTV-ready karaoke video (Windows).
# Start it by double-clicking ProjectRace.bat
$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
Set-Location -LiteralPath $PSScriptRoot

Write-Host ''
Write-Host '=============================================================='
Write-Host '  PROJECT RACE'
Write-Host '  An up-to-date song database is the key success factor.'
Write-Host '=============================================================='

$py = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath '.setup_done') -or -not (Test-Path -LiteralPath $py)) {
    Write-Host ''
    Write-Host 'First run on this PC - setting things up (15-25 minutes)...'
    try {
        & (Join-Path $PSScriptRoot 'setup.ps1')
    } catch {
        Write-Host ''
        Write-Host ("!! Setup did not finish: " + $_.Exception.Message) -ForegroundColor Red
        Read-Host 'Take a screenshot of this window, then press Enter to close'
        exit 1
    }
}
# add anything a newer version needs to an existing setup (quick, one-time)
$hasKakasi = $true
try { & $py -c 'import pykakasi' 2>$null; if ($LASTEXITCODE -ne 0) { $hasKakasi = $false } } catch { $hasKakasi = $false }
if (-not $hasKakasi) {
    Write-Host 'Adding Japanese support (one-time)...'
    try { & $py -m pip install --quiet pykakasi } catch { }
}

function Clean-Path([string]$s) {
    if (-not $s) { return '' }
    $s = $s.Trim()
    if ($s.StartsWith('& ')) { $s = $s.Substring(2).Trim() }
    return $s.Trim('"').Trim("'")
}
function Ask-File([string]$prompt) {
    while ($true) {
        Write-Host $prompt
        $f = Clean-Path (Read-Host)
        if ($f -and (Test-Path -LiteralPath $f -PathType Leaf)) { return (Resolve-Path -LiteralPath $f).Path }
        Write-Host "  That file wasn't found. Drag the file itself (not its folder) into this window." -ForegroundColor Yellow
    }
}

$ff = ''
if (Test-Path -LiteralPath '.ffmpeg_path') { $ff = ([IO.File]::ReadAllText((Join-Path $PSScriptRoot '.ffmpeg_path'))).Trim() }
$ffprobe = if ($ff) { Join-Path (Split-Path -Parent $ff) 'ffprobe.exe' } else { 'ffprobe' }
$audioExts = @('.mp3', '.m4a', '.wav', '.aac', '.flac')

while ($true) {
    Write-Host ''
    $video = Ask-File 'Drag the VIDEO file into this window, then press Enter:'
    while ($true) {
        $lyr = Ask-File 'Drag the LYRICS text file (.txt) - or a .kas you fixed in 卡拉字幕精灵 (the video follows it) - into this window, then press Enter:'
        if ($lyr -match '\.(txt|lrc|ass|kas)$') { break }
        if ($lyr -match '\.kax$') {
            Write-Host '  This is a 卡拉字幕精灵 PROJECT file (.kax) - Project Race cannot read it.' -ForegroundColor Yellow
            Write-Host '  In 卡拉字幕精灵 save / export the lyrics as a .kas file, then drag that .kas in here.' -ForegroundColor Yellow
            continue
        }
        Write-Host '  The lyrics must be a plain .txt file (in Notepad: File > Save As, Encoding: UTF-8),' -ForegroundColor Yellow
        Write-Host '  or a .kas / .ass lyric file you edited.' -ForegroundColor Yellow
    }
    $edited = $lyr -match '\.ass$'
    if ($edited) {
        Write-Host 'Using your edited lyric file exactly as it is (no automatic timing).' -ForegroundColor Cyan
    }

    $runArgs = @($video, $lyr)
    $dir = Split-Path -Parent $video
    $files = Get-ChildItem -LiteralPath $dir -File | Where-Object { $audioExts -contains $_.Extension.ToLower() }
    $inst = $files | Where-Object { $_.Name -like ('*' + [char]0x4F34 + [char]0x594F + '*') } | Select-Object -First 1   # 伴奏
    $orig = $files | Where-Object { $_.Name -like ('*' + [char]0x539F + [char]0x5531 + '*') } | Select-Object -First 1   # 原唱
    if ($inst) { Write-Host ('Found the instrumental: ' + $inst.Name); $runArgs += @('--instrumental-file', $inst.FullName) }
    if ($orig) { Write-Host ('Found the original singer: ' + $orig.Name); $runArgs += @('--original-file', $orig.FullName) }

    $hasSound = ''
    try { $hasSound = (& $ffprobe -v error -select_streams a -show_entries stream=index -of csv=p=0 $video 2>$null | Out-String).Trim() } catch { }
    if (-not $hasSound) {
        if ($orig) { $runArgs += @('--audio-file', $orig.FullName) }
        else {
            Write-Host ''
            Write-Host 'This video has no sound of its own.'
            $a = Ask-File 'Drag the matching AUDIO file (.m4a / .mp3 / .aac / .wav) into this window, then press Enter:'
            $runArgs += @('--audio-file', $a)
        }
    }

    if ($lyr -match '\.kas$') {
        # a .kas the team fixed: make the video again with exactly that timing (same card, logo, audio
        # and colour as the first time - Project Race remembers them), no questions
        Write-Host 'Making the video again from your .kas timing (same settings as the first time)...' -ForegroundColor Cyan
        $lastOut = Join-Path $PSScriptRoot 'work\last_output.txt'
        Remove-Item -LiteralPath $lastOut -ErrorAction SilentlyContinue
        $lastWarn = Join-Path $PSScriptRoot 'work\last_warning.txt'
        Remove-Item -LiteralPath $lastWarn -ErrorAction SilentlyContinue
        & $py (Join-Path $PSScriptRoot 'race.py') @runArgs --max-height 1080
        Write-Host ''
        if (Test-Path -LiteralPath $lastWarn) {
            # e.g. the video is shorter than the lyrics: say it again at the end, where it is seen
            Write-Host ('WARNING: ' + (Get-Content -LiteralPath $lastWarn -Encoding UTF8 -Raw).Trim()) -ForegroundColor Red
            Write-Host ''
        }
        if (Test-Path -LiteralPath $lastOut) {
            $newVideo = (Get-Content -LiteralPath $lastOut -Encoding UTF8 -TotalCount 1).Trim()
            Write-Host 'The NEW video (made from your .kas) is here - the folder opens now:' -ForegroundColor Cyan
            Write-Host "  $newVideo" -ForegroundColor Cyan
            Write-Host '  (If your video player still shows the old one, close the player and open the file again.)'
            try { Invoke-Item -LiteralPath (Split-Path -Parent $newVideo) } catch { }
        } else {
            Write-Host 'The video was NOT made - read the messages above.' -ForegroundColor Yellow
        }
        Write-Host ''
        $more = Read-Host 'Make another song? (y = yes, Enter = close)'
        if ($more -notmatch '^(y|yes)$') { break }
        continue
    }

    # always two audio tracks: TRACK 1 = vocal (original singer), TRACK 2 = instrumental
    $runArgs += @('--audio', 'tracks')

    # handbook: video max 1080p (1920x1080)
    $runArgs += @('--max-height', '1080')

    # who sings (man / woman / duet) is found out automatically: looked up online, and from the singing
    if (-not $edited) { $runArgs += @('--voice', 'auto') }

    Write-Host ''
    $cs = Read-Host 'Does this music video already show its own lyrics on screen? (y = blur them, Enter = no)'
    if ($cs -match '^(y|yes)$') { $runArgs += '--cover-subs' }

    $pinyin = 0
    $text = [IO.File]::ReadAllText($lyr)
    # pinyin (Chinese) / romaji (Japanese, Korean, Thai) are now always added, as the handbook requires
    if ($false) {
        Write-Host ''
        Write-Host 'These lyrics have Chinese characters. Show Hanyu Pinyin above them?'
        Write-Host '  1 = No pinyin'
        Write-Host '  2 = Pinyin version only'
        Write-Host '  3 = Make both (takes about twice as long)'
        Write-Host '  (Pinyin shows Mandarin pronunciation - best for Mandarin songs, not Cantonese/Hokkien.)'
        $pq = Read-Host 'Choose 1, 2 or 3 (Enter = 1)'
        if ($pq -eq '2') { $pinyin = 2 } elseif ($pq -eq '3') { $pinyin = 3 }
    }

    if (-not $edited) {
        # opening card (first 5 seconds): song / singer / composer / lyricist / subtitling CLD_<name>_<MMYY>
        Write-Host ''
        Write-Host 'Who made this song? (opening card: Subtitling : CLD_<name>_<month><year>)'
        Write-Host '  1 = XIAO QING'
        Write-Host '  2 = XIAO JIN'
        Write-Host '  3 = XIAO TIAN'
        $makerFile = Join-Path $PSScriptRoot 'work\last_maker.txt'
        $lastMaker = ''
        if (Test-Path -LiteralPath $makerFile) { $lastMaker = (Get-Content -LiteralPath $makerFile -TotalCount 1).Trim() }
        $mk = Read-Host ("Choose 1, 2 or 3" + $(if ($lastMaker) { " (Enter = $lastMaker, same as last time)" } else { '' }))
        if (-not $mk) { $mk = $lastMaker }
        if ($mk -match '^[123]$') {
            $runArgs += @('--maker', $mk)
            New-Item -ItemType Directory -Force -Path (Split-Path $makerFile) | Out-Null
            Set-Content -LiteralPath $makerFile -Value $mk
        }
        # song name (in capitals), singer, composer and lyricist for the opening card are filled in
        # automatically: from 'Singer - Song - Language' and looked up online (Genius)
    }

    $race = Join-Path $PSScriptRoot 'race.py'
    if ($pinyin -ne 2) { & $py $race @runArgs }
    if ($pinyin -eq 2 -or $pinyin -eq 3) {
        if ($pinyin -eq 3) { Write-Host ''; Write-Host 'Now making the pinyin version...' }
        & $py $race @runArgs --pinyin
    }
    Write-Host ''
    if ($edited) {
        Write-Host "Your new video is in the same folder as the edited lyrics: '... karaoke edited.mp4'." -ForegroundColor Cyan
    } else {
        Write-Host 'IMPORTANT: read the LYRICS CHECK above before using the video.' -ForegroundColor Cyan
        Write-Host "Everything for this song is in ONE folder next to the video, named 'Singer - Song - Language':"
        Write-Host '  the karaoke video, ... karaoke check.txt, <name>.kas (open in 卡拉字幕精灵 to check),'
        Write-Host '  <name> - 1.mp3 (original singer) and <name> - 2.mp3 (music only).'
    }
    try { Invoke-Item -LiteralPath $dir } catch { }

    Write-Host ''
    $more = Read-Host 'Make another song? (y = yes, Enter = close)'
    if ($more -notmatch '^(y|yes)$') { break }
}
