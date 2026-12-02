PROJECT RACE STUDIO  —  Project Race + PolyKara in one app  (new project, 2026-12-02)
=====================================================================================
One icon, one window. Project Race makes the songs; PolyKara's subtitle editor fixes them.
The real Project Race (ProjectRace-Windows-v3.4) and G:\PolyKara are not changed by this project.

OPEN IT
  Double-click "Project Race Studio.bat" once: a "Project Race Studio" icon appears on the Desktop.
  After that, double-click the icon. Closing the window stops everything behind it.

THE TABS
  制作 Project Race   Project Race 单曲 inside the app
      1. Drag the MV and the lyrics .txt (or a fixed .kas) into the window, or press 选择… / 选文件夹…
         (several song folders at once = straight into the list)
      2. The opening card (singer / song / language / composer / lyricist) fills itself in; change it if needed
      3. Choose who made it, press ▶ 开始制作. Songs are made one after another; the list shows
         ✔ 完成 / ⚠ 请检查 / ✖ 失败. The list is kept when the app is closed.
      4. A finished song has a ✏ 修改 button (or double-click it): it opens in the subtitle editor.
      批量… (batch): choose ONE big folder with a folder per song inside it (MV + lyrics .txt). Every new
         song is added to the list and made one after another (the PC does not sleep). Songs already made
         (a karaoke video there, or only a .kas = a finished song) and folders without MV / lyrics are skipped
         and listed before it starts.
  Songs              every song in the app (finished Project Race songs appear here by themselves)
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
      - Save (Ctrl+S); Make video = Project Race makes the video again from this timing: only the changed
        times / words are written into the song's own .kas (font, colours, places stay; the old .kas is kept
        as "<name>.kas.bak-<time>"), same opening card / logo / audio, no AI run again. Progress: 制作 tab.
  Settings / Help    PolyKara's

FOLDERS
  race\        Project Race (race.py, its Python in race\.venv, fonts, templates, branding)
  polykara\    PolyKara (engine, web pages, songs.csv, work); models\ points to G:\PolyKara\models
  studio\      the app: studio.py (window + link), race_jobs.py (the song list)
  race\polykara_link.py   opens a song in PolyKara and brings the fixes back into the .kas

FOR LATER
  - one setup.exe for other PCs (both engines inside)
  - PolyKara's own program (Rust) is built on the D:\PolyKara PC; changes there need that PC
