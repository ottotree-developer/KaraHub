# SongHub Studio

One icon, one window: make the song and fix it in the same place.
Project Race makes the video; PolyKara's subtitle editor fixes the timing. They are two
engines under one app — you never leave the window.

## Install (one click)

**New PC:** download **[`install.cmd`](https://raw.githubusercontent.com/ottotree-developer/KaraHub/main/install.cmd)**
(right-click → *Save link as…*) and double-click it. Or paste this into PowerShell:

```
irm https://raw.githubusercontent.com/ottotree-developer/KaraHub/main/app/install.ps1 | iex
```

It downloads SongHub Studio into `%USERPROFILE%\SongHubStudio` (`C:\SongHubStudio` when the user folder's name has
other than plain letters; set `SONGHUB_DIR` for another folder) and sets up everything it needs, by itself:

1. the subtitle-editor engine (`polykara-cli.exe`, from this repo's release **engine**)
2. Microsoft WebView2 (the window; Windows 11 already has it)
3. Python 3.11, ffmpeg and the AI tools (`engine\maker\setup.ps1`: winget when there is one, else python.org /
   gyan.dev directly; the first time 15-25 minutes and about 3 GB)
4. the *SongHub Studio* icon on the Desktop — then the app opens.

A copy that is already there (a ZIP, a git clone): double-click **`SongHub Studio.bat`** — the first time it runs
the same setup. Running `install.cmd` again is always safe: only what is missing or out of date is done.

## Open it

Double-click the *SongHub Studio* icon on the Desktop (or `SongHub Studio.bat`). Closing the window stops
everything behind it. When a part is missing, or an update changed `engine\maker\setup.ps1` (new Python packages),
the app opens the setup window by itself and opens again when it is done (`KARAHUB_NO_SETUP=1` turns this off).

## Updates (colleagues' PCs)

Each time SongHub Studio opens it checks github.com/ottotree-developer/KaraHub. When there is a newer version it is
downloaded, written over the program files, a "SongHub Studio 已自动更新" message shows, and the app opens again.
Songs, work folders and `.venv` are not touched. No internet = it opens as it is.
Not on a PC with a `.git` folder (the developer's: `git pull` there), or with `KARAHUB_NO_UPDATE=1`. See `app/update.py`.
A newer editor engine on the release **engine** is downloaded too, on PCs whose engine came from there
(git clones included; an engine put in place by hand is left alone).
A change to `engine\maker\setup.ps1` (new Python packages) makes the app run setup again by itself.

## The tabs

- **制作 Project Race** — make songs inside the app.
  1. Drag the MV and the lyrics `.txt` (or a fixed `.kas`) into the window, or press 选择… / 选文件夹…
     (several song folders at once go straight into the list).
  2. The opening card (singer / song / language / composer / lyricist) fills itself in; change it if needed.
  3. Choose who made it, press **▶ 开始制作**. Songs are made one after another; the list shows
     ✔ 完成 / ⚠ 请检查 / ✖ 失败. The list is kept when the app is closed.
  4. A finished song has a **✏ 修改** button (or double-click it): it opens in the subtitle editor.
  - **批量…** (batch): choose ONE big folder with a folder per song inside it (MV + lyrics `.txt`). Every
    new song is added to the list and made one after another (the PC does not sleep). Songs already made
    (a karaoke video there, or only a `.kas` = a finished song) and folders without MV / lyrics are skipped
    and listed before it starts.
- **Songs** — every song in the app (finished Project Race songs appear here by themselves).
- **(song tab)** — PolyKara's subtitle editor, SAYATOO-style:
  - each line is a box on two alternating rows; words are cells; the time between words is an empty cell;
  - drag a word's edge: pull away = empty space, push into the next word = it gets shorter;
    Shift+drag = two joined words move together;
  - the dark band under a line (corner mark): drag = move the line, drag its ends = stretch the line;
  - right-click a word / empty cell / line: change, insert, delete, merge, split words (yester|day),
    split / join lines, clear timing, who sings it, play the line;
  - pick several lines: Ctrl+A all, Shift+click a range, Ctrl+click one more; drag one = move them all;
    Ctrl+Shift+←/→ nudge, Delete, right-click for more;
  - Lyrics ▾ → 认出演唱者标记: 男： 女: (合) at the start of a row become the singer;
  - Save (Ctrl+S); **Make video** = Project Race makes the video again from this timing: only the changed
    times / words are written into the song's own `.kas` (font, colours, places stay; the old `.kas` is kept
    as `<name>.kas.bak-<time>`), same opening card / logo / audio, no AI run again. Progress: 制作 tab.
- **Settings / Help** — PolyKara's.

## Everything each tab does (details)

Kept from the old README.txt, with the Dec 2026 additions (LRC lyrics, intro cut, syllable wipe, Tamil romanization, QC column, SAYATOO hand-off, title rows left out). The top of the window has an **EN / 中文** switch.

`	ext
THE TABS
  制作 Project Race   Project Race 单曲 inside the app
      1. Drag the MV and the lyrics .txt / .lrc (or a fixed .kas) into the window, or press 选择… / 选文件夹…
         An .lrc (KuGou, NetEase, QQ Music, LRCLIB…): its rows are put in time order, a chorus written once
         with several time tags is written out each time it is sung, translations under the same time and
         word tags are left out, 作词 / 作曲 lines fill the opening card, and its line times guide the timing
         (the shift between the LRC and the MV is found by itself; an LRC that doesn't fit the MV is not used).
         In a song folder / batch, a .txt is used first, else an .lrc.
         Not sung, so left out (Dec 2026): the "歌名 - 歌手" row lyric sites put at 0:00 ("CAN'T SAY (Explicit) -
         Travis Scott", "求真(…)-周深"; checked against the LRC's [ti:] / [ar:] and the file name), the info block
         before the song ("专辑名称：…", "吉他：…", "项目统筹：…"), and a singer's name alone ("Halsey："). A first
         sung line that is just the title ("The good life", no dash) stays; 男： / 女： / 合： marks stay.
         The LRC's own romanization is never used — Project Race makes its own pinyin / romaji / romanization.
         Left out: a romanization line under the same time, a romanization line with its own time right after
         the line, and a romanization in brackets after the line ("君の声 (kimi no koe)"). A Latin line counts
         as romanization only when it sounds like Project Race's own romanization of the line before it, so
         real English lines in a K-pop / J-pop song stay.
         The LRC is only a guide: a line is moved to its LRC time only when the singing agrees (the timing
         AI is as sure there and the listening AI heard as much of it there). Otherwise the line stays where
         it is sung and the LYRICS CHECK says "LRC time looks wrong"; many such lines = "❌ THIS LRC DOES NOT
         FIT THIS VIDEO WELL" (its line order may be wrong too: check the LRC, or use a .txt).
      Fonts: 华语 = 方正细圆简体 (Simplified); 粤语 / 闽南语 / 日语 = 方正细圆繁体 (Traditional) when the PC has it,
         else Microsoft JhengHei. Characters: 华语 lyrics are made Simplified, 粤语 / 闽南语 Traditional
         (Japanese kanji are left as written). A remake from a team .kas keeps that .kas's own font.
      Start and end of the MV that are not the song are cut off:
         - end: after the last line, at the first silence of 1 s+ when something else follows (credits, scenes)
         - start (Dec 2026): the song's music is followed back from the first line through the separated
           instrumental track; a 1 s+ gap without music ends it, and what comes before (a scene, talking,
           silence, a logo jingle) is cut. The song's own intro (前奏) always stays, music playing under talk
           counts as the song, and a song that opens a cappella is never cut into. Only cuts of 2 s or more.
           The karaoke video, the (无字幕) video, - 1 / - 2 .mp3 and the .kas all start at the same new point;
           the LYRICS CHECK says "✂ Cut off the first … s" and gives every time in the shorter video.
           A remake cuts the same way again. The editor then plays the (无字幕) video (same timeline).
           RACE_TRIM_START=0 turns it off.
      The wipe follows the voice (Dec 2026): the timing AI places every letter, so each syllable of a word in
         Latin letters gets its own time — "gembira" sung gem-bi-raaaa is wiped gem, bi, then "ra" held, not
         evenly over the whole word. Used for the video; the .kas keeps every word whole, as the team writes
         them (RACE_KAS_SYL=1 would cut held words into syllable elements; RACE_SYLLABLES=0 turns it all off).
         A word whose LAST syllable is a long note (gembi-raaaa) ends sooner: the start of a word matters more,
         so the word ends where an even wipe reaches "ra" just as it is sung, and "ra" is not drawn out (the
         line itself stays on screen for the whole note). A long note in the middle of a word is left alone.
         RACE_HELDFIT=0 turns this off.
      Tamil (淡米尔语) lyrics in Tamil script get a romanization over each word, in the .kas and the video, as
         singers read it on Tamil lyric sites: நான் உன்னை காதலிக்கிறேன் = naan unnai kaadhalikkiraen (long vowels
         doubled, ழ = zh, stops as sung: அன்பே anbae, கற்று katru, என்று endru). Tamil already written in Latin
         letters gets none.
         (several song folders at once = straight into the list)
      2. The opening card (singer / song / language / composer / lyricist) fills itself in; change it if needed
      3. Choose who made it, press ▶ 开始制作. Songs are made one after another; the list shows
         ✔ 完成 / ⚠ 请检查 / ✖ 失败. The list is kept when the app is closed.
      4. A finished song has a ✏ 修改 button (or double-click it): it opens in the subtitle editor.
         用 SAYATOO 修改: opens the song's .kas in 卡拉字幕精灵 itself (it asks for administrator rights, like
         a double-click). SAYATOO takes in only the lyrics from a .kas: drag the video in yourself. Studio
         copies its path for you — the (无字幕) video when there is one (same timeline as the .kas, also when
         the MV's start was cut, and H.264), else the MV (an AV1 / VP9 MV may not play in SAYATOO: remake
         the video to get the (无字幕) one). When SAYATOO is already open, Studio asks first.
         When done: 文件 → 导出 → KAS, to the song folder or the Desktop, name unchanged. NOT 保存: that
         writes SAYATOO's own .kax (compressed, unreadable here). Then press "🔁 SAYATOO 改好了，重做视频":
         an export on the Desktop / Documents / Downloads is found by its name and put in the song folder
         (the old .kas kept as .kas.bak-<time>), and the video is made again from it (same card / logo /
         colours / audio, the start cut the same way).
         If SAYATOO does not load the song: 文件夹 opens the song folder with the .kas selected, to drag in.
      批量… (batch): choose ONE big folder with a folder per song inside it (MV + lyrics .txt). Every new
         song is added to the list and made one after another (the PC does not sleep). Songs already made
         (a karaoke video there, or only a .kas = a finished song) and folders without MV / lyrics are skipped
         and listed before it starts.
  Songs              every song in the app (finished Project Race songs appear here by themselves)
      用 SAYATOO 修改 / 🔁 SAYATOO 改好了，重做视频 (toolbar and right-click): the same as on the 制作 page, for
      any Project Race song — also one taken off the 制作 list. Pick one song first.
      QC column: tick a song once you have checked it (saved in engine\maker\work\qc.json, with the date — hover the
      tick). Ticking does not change which songs are selected. "All statuses" ▾ → QC 还没做 / QC 做好了 lists
      just those. When a song's video is made again, its QC tick is taken off (the new video needs a check).
  (song tab)         PolyKara's subtitle editor, SAYATOO-style:
      - each line is a box on two alternating rows; words are cells; the time between words is an empty cell
      - drag a word's edge: pull away = empty space, push into the next word = it gets shorter;
        Shift+drag = two joined words move together
      - the dark band under a line (corner mark): drag = move the line, drag its ends = stretch the line
      - right-click a word / empty cell / line: change, insert, delete, merge, split words (yester|day),
        split / join lines, clear timing, who sings it, play the line
      - pick several lines: Ctrl+A all, Shift+click a range, Ctrl+click one more; drag one = move them all;
        Ctrl+Shift+←/→ nudge, Delete, right-click for more
      - Lyrics ▾ → 认出演唱者标记: 男： 女: (合) at the start of a row become the singer
      - Lyrics ▾ → Open a file… with an .lrc that has only line times (or a .txt): it offers "用 Project Race 逐字
        对时间" — Project Race times every word on this song's MV (the LRC's line times guide it and are checked
        against the singing; credit and translation lines are left out), and the result opens in the editor
        (Save to keep it, Ctrl+Z to undo). In 制作 / 批量, a line-only LRC is always timed word by word.
      - Save (Ctrl+S); Make video = Project Race makes the video again from this timing: only the changed
        times / words are written into the song's own .kas (font, colours, places stay; the old .kas is kept
        as "<name>.kas.bak-<time>"), same opening card / logo / audio, no AI run again. Progress: 制作 tab.
  Settings / Help    PolyKara's
`

## Layout

```
install.cmd                 one-click install (new PC: this file alone is enough)
SongHub Studio.bat          double-click to open (sets up first when something is missing)
app/                        the app itself — one window over both engines
  studio.py                   the window (WebView2) + the bridge to Python
  race_jobs.py                the 制作 song list
  install.ps1                 the installer / repair (install.cmd, the .bat and the app run it)
  update.py                   updates itself from GitHub when it opens
  make_shortcut.ps1           puts the Desktop icon
  branding/                   the app icon
engine/
  maker/                    the video maker  (Project Race)
    race.py                   makes one video from an MV + lyrics
    app.py, race_queue.py, race_cloud.py   helpers / batch mode / upload
    polykara_link.py          opens a song in the editor and brings the fixes back into its .kas
    templates/ fonts/ branding/
    setup.ps1                 Python, ffmpeg and the AI tools (.venv) on this PC (install.ps1 runs it)
    README.md                 how the maker builds the video (reference)
  editor/                   the subtitle editor engine  (PolyKara)
    polykara-cli.exe          the engine (built on the PolyKara PC; not in git: the release "engine")
    web/                      the pages the window shows
    data/ readings/ polykara.toml
    models/                   AI models — a junction to G:\PolyKara\models (not in git)
```

Only the app and the two engines; nothing in here is a separate program to open on its own.
The real Project Race and the standalone PolyKara on the PolyKara PC are not changed by this project.

## Setup

`install.cmd` / `app\install.ps1` does all of it (see [Install](#install-one-click)). By hand:

- **Python (the maker):** `engine\maker\setup.ps1` makes `engine\maker\.venv` (an existing one is kept and
  topped up) and finds or downloads ffmpeg.
- **The editor engine:** `polykara-cli.exe` in `engine\editor\` (its `web/`, `data/`, `readings/`,
  `polykara.toml` are already here). The installer downloads it from the release **engine**. On the PolyKara PC
  `engine\editor\models` can point at `G:\PolyKara\models` (a junction). The engine and the AI models are kept out of git.

### In a browser (other computers on the network)

`app\web.py` serves the whole app (制作, Songs, the subtitle editor, Settings, Help) and the benchmark (`/bench/`)
to browsers on the same network, behind a password. To set it up on the studio PC (as administrator):

```
powershell -ExecutionPolicy Bypass -File app\install-web.ps1              # port 8088; prints the address and password
powershell -ExecutionPolicy Bypass -File app\install-web.ps1 -Password x  # a new password; -Remove takes it away
```

It starts with Windows (task "SongHub Studio Web"), uses the same editor engine as the desktop window, and keeps
files uploaded from browsers in `app\web-uploads`. Picking or dropping files uploads them to the studio PC; the
song's folder button lists its files to download. SAYATOO still opens only on the studio PC itself.
`bench\dashboard\serve.py` alone serves just the benchmark.

### Publishing the editor engine

Build `polykara-cli.exe` on the PolyKara PC, then put it on the release **engine** (made once), replacing the old one:

```
gh release create engine --repo ottotree-developer/KaraHub --title "Editor engine" --notes "polykara-cli.exe for SongHub Studio" polykara-cli.exe
gh release upload engine polykara-cli.exe --repo ottotree-developer/KaraHub --clobber
```

New installs take it straight away; installed PCs take it the next time they open SongHub Studio.

## For later

- The editor engine (Rust) is built on the PolyKara PC; changes there need that PC.
