# Times every song in <Bench>\songs with one listening model (RACE_LISTENER) and scores it against the team's .kas.
#   <Bench>\songs\<lang>-<n>.mp4 + <lang>-<n>.kas (the team's timing); run lyrics.py once first for the .txt files.
#   powershell -ExecutionPolicy Bypass -File bench\bench.ps1 -Bench D:\KaraBench -Model medium   (then turbo, large-v3)
# Each model runs from its own copy of engine\maker (race.py caches its work per video in maker\work).
# Rows go to <Bench>\results.jsonl; python bench\summarize.py <Bench>\results.jsonl prints the tables.
param([Parameter(Mandatory)][string]$Bench, [Parameter(Mandatory)][string]$Model)
$ErrorActionPreference = 'Continue'
$src = Join-Path (Split-Path -Parent $PSScriptRoot) 'engine\maker'
$py = "$src\.venv\Scripts\python.exe"
$maker = "$Bench\maker-$Model"
if (-not (Test-Path "$maker\race.py")) {
    robocopy $src $maker /E /XD .venv work __pycache__ /NFL /NDL /NJH /NJS /NP | Out-Null
}
# race.py takes the language from the last " - " part of the name, as the team names songs
$names = @{ en = "english"; ja = "japanese"; ko = "korean"; ms = "malay"; zh = "mandarin"; yue = "cantonese"; nan = "hokkien" }
$env:RACE_ASK = '0'; $env:RACE_LISTENER = $Model; $env:PYTHONIOENCODING = 'utf-8'; $env:PYTHONUTF8 = '1'
foreach ($v in Get-ChildItem "$Bench\songs" -Filter *.mp4 | Sort-Object Name) {
    $id = $v.BaseName; $lang = $id.Split('-')[0]
    $out = "$Bench\out\$Model\$id"
    if (Get-ChildItem $out -Filter *.kas -ErrorAction SilentlyContinue) { "skip $id"; continue }
    New-Item -ItemType Directory -Force $out | Out-Null
    $t = [Diagnostics.Stopwatch]::StartNew()
    & $py "$maker\race.py" $v.FullName "$Bench\songs\$id.txt" --no-render --out $out --name "$id - $($names[$lang])" *> "$out\run.log"
    $code = $LASTEXITCODE; $secs = [int]$t.Elapsed.TotalSeconds
    $hyp = Get-ChildItem $out -Filter *.kas | Select-Object -First 1
    $cut = 0.0; $heard = 0
    if ($hyp) {
        # race.py cuts a scene / silence off the start; its .kas times are on the shorter video
        $m_ = Select-String -Path "$out\run.log" -Encoding UTF8 -Pattern 'Cut off the first ([0-9.]+) s' | Select-Object -First 1
        if ($m_) { $cut = [double]::Parse($m_.Matches[0].Groups[1].Value, [Globalization.CultureInfo]::InvariantCulture) }
        $heard = @(Select-String -Path "$out\run.log" -Encoding UTF8 -Pattern 'listening skipped').Count
        $sc = (& $py "$PSScriptRoot\score.py" $maker "$Bench\songs\$id.kas" $hyp.FullName ([string]::Format([Globalization.CultureInfo]::InvariantCulture, '{0}', $cut)) 2>$null | Select-Object -Last 1)
    } else { $sc = '{"error": "no kas"}' }
    $row = "{""model"": ""$Model"", ""id"": ""$id"", ""secs"": $secs, ""exit"": $code, ""cut"": $cut, ""skipped_listening"": $heard, ""score"": $sc}"
    Add-Content -Encoding UTF8 "$Bench\results.jsonl" $row
    $row
}
"=== DONE $Model"
