# Project Race Studio

One icon, one window: make the song and fix it in the same place.
Project Race makes the video; PolyKara's subtitle editor fixes the timing. They are two
engines under one app — you never leave the window.

## Open it

1. Double-click **`Project Race Studio.bat`** once: a *Project Race Studio* icon appears on the Desktop.
2. After that, double-click the icon. Closing the window stops everything behind it.

(First time on a new PC: run `engine\maker\setup.ps1` to build the Python environment, and put the
subtitle-editor engine in place — see [Setup](#setup).)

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

## Layout

```
Project Race Studio.bat     double-click to open
app/                        the app itself — one window over both engines
  studio.py                   the window (WebView2) + the bridge to Python
  race_jobs.py                the 制作 song list
  make_shortcut.ps1           puts the Desktop icon
  branding/                   the app icon
engine/
  maker/                    the video maker  (Project Race)
    race.py                   makes one video from an MV + lyrics
    app.py, race_queue.py, race_cloud.py   helpers / batch mode / upload
    polykara_link.py          opens a song in the editor and brings the fixes back into its .kas
    templates/ fonts/ branding/
    setup.ps1                 builds the Python environment (.venv) on this PC
    README.md                 how the maker builds the video (reference)
  editor/                   the subtitle editor engine  (PolyKara)
    polykara-cli.exe          the engine (built on the PolyKara PC; not in git)
    web/                      the pages the window shows
    data/ readings/ polykara.toml
    models/                   AI models — a junction to G:\PolyKara\models (not in git)
```

Only the app and the two engines; nothing in here is a separate program to open on its own.
The real Project Race and the standalone PolyKara on the PolyKara PC are not changed by this project.

## Setup

- **Python (the maker):** `engine\maker\setup.ps1` makes `engine\maker\.venv` and finds ffmpeg.
- **The editor engine:** build `polykara-cli.exe` on the PolyKara PC and copy it into `engine\editor\`
  (its `web/`, `data/`, `readings/`, `polykara.toml` are already here); point `engine\editor\models`
  at `G:\PolyKara\models` (a junction). The engine and the AI models are kept out of git.

## For later

- One `setup.exe` for other PCs (both engines inside).
- The editor engine (Rust) is built on the PolyKara PC; changes there need that PC.
