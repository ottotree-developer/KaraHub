# The video maker (component reference)

This is the **maker** engine of **Project Race Studio** — the part that turns an MV + lyrics into the
karaoke video. In the Studio you never run it directly: the app (`app/studio.py`) drives `race.py` for
you from the **制作 Project Race** tab, and `polykara_link.py` carries fixes between the video and the
subtitle editor. The notes below describe the maker on its own (its old standalone `.bat` launchers are
not shipped with the Studio; `setup.ps1` here still builds its Python `.venv`).

---

PROJECT RACE  —  video maker, version 3.4 (Nov 2026)  —  Mac and Windows
An up-to-date song database is the key success factor.
==========================================================

>>> 新：Project Race 单曲（有按钮的窗口，一首首做）  —  双击 "Project Race 单曲.bat"
    1. 把 MV 和 歌词 .txt（或改好的 .kas）拖进窗口（也可以拖整个歌曲文件夹，几个文件夹一起拖 = 批量）
    2. 抬头文字（歌星 / 歌名 / 语言 / 作曲 / 作词）会自动填好，可以改；几个人用逗号 , 隔开
    3. 选谁制作，按「开始制作」。可以先「加入列表」几首，一首接一首做；做的时候电脑不会睡眠
    4. 做好后：✔ 完成 / ⚠ 请检查 / ✖ 失败；双击列表里的歌 = 打开它的文件夹
    第一次在新电脑上用，会先自己安装（15–25 分钟），然后桌面会自动出现 "Project Race 单曲" 图标，
    以后双击桌面图标就好。（ProjectRace 文件夹放好后不要再移动；移动了就再双击一次 Project Race 单曲.bat。）
    旧的 ProjectRace.bat 也照样可以用。
    歌词 .txt 最上面可以写  作曲：…  作词：…  ，就会用你写的。

Project Race turns a music video and its lyrics into a KTV-ready karaoke
video, so new songs can reach our rooms quickly:
  - lyrics timed automatically to the singer (AI), word by word
  - works with lyrics in any language and script
  - screen lines split by the singer's pauses (paste lyrics in any layout)
  - two-line KTV layout with a colour wipe, title card and countdown dots
  - KTV audio: LEFT = music only, RIGHT = original singer (原唱/伴唱 switch)
  - needs only TWO files per song: the music video and the lyrics
    (the music-only side is made by AI from the video's own sound)
  - uses an official 伴奏 / instrumental file if one is in the folder
  - optional Hanyu Pinyin above Chinese characters (plain + pinyin in one run)
  - optional blur of a music video's own lyrics, so only ours show (it finds
    where those lyrics are and blurs just that strip; if it can't find them it
    blurs the bottom of the picture as before)
  - leaves out lyric rows that aren't sung in this video (extra verses,
    a chorus written more times than it is sung) and says which ones
  - a LYRICS CHECK after every song that flags lyrics that don't match
  - lines with only faint background voice are now KEPT (the team's finished
    .kas keep them). To leave them out as before: --drop-faint
  - NEW (Nov 25): timing checked twice. The listening AI hears the whole song and
    gives "anchor" times; the lyrics are matched again around any line that drifted
    more than 1 s (a stuck chorus can no longer push the rest of the song late).
    Compared with 26 of the team's hand-timed songs (see TIMING TEST below).
  - NEW: uses the NVIDIA graphics card automatically when there is one (about 10x faster)
  - NEW: a word starting with a capital letter starts a new screen line
    ("I love you / My friend is you"), except I / I'm / I'll, ALL-CAPS words and names
  - NEW: each finished song goes into its own folder next to the video,
    named "Singer - Song - Language" (video, .kas, - 1.mp3, - 2.mp3, check, ...)
  - Thai: romanization one syllable at a time (bpai, ter, tee), never inside a word
  - NEW (Nov 26): opening card for the first 5 seconds — song name, Singer, Composer, Lyricist,
    Subtitling : CLD_<Xiao Qing / Xiao Jin / Xiao Tian>_<MMYY>. ProjectRace.bat asks who made the song
    (remembers the last answer) and the composer / lyricist ("作词：" / "作曲：" lines at the top of the
    lyrics .txt are used automatically). Race mode: #qing / #jin / #tian in the folder name, or
    "maker": "1" / "2" / "3" in race_settings.json. The card always shows 5 seconds; when lyrics are on screen then, it moves up above them.
    The labels follow the song's language: 华语 歌星/作曲/作词/字幕制作; 马来语/印尼语 Penyanyi/Komposer/
    Lirik/Pembuatan Lirik; others Singer/Composer/Lyricist/Subtitle Maker. The date is month + year (1126 = Nov 2026).
  - NEW: verses the music video doesn't sing (replaced by a spoken scene, e.g. NIKI - Oceans & Engines) are
    left out automatically when the listening AI hears talking there and those lyrics nowhere in the video.
  - NEW: department logo (branding\logo.tif) as placed in JianYing: position 1320 / -700, size 20,
    opacity 30 (size 20 = the logo fitted to the frame, then 20 %: about 300 px wide), on the whole video.
    --no-logo leaves it out. Animated like JianYing: every 40 s it is shown 30 s (rotates in over 5 s,
    rotates out over 5 s) and gone 10 s. The opening card slides up in (0.8 s) and slides up out (0.8 s).
  - NEW: the .kas and the video are linked. Fix the timing / words in the .kas with 卡拉字幕精灵 and save,
    then in ProjectRace.bat drag in the VIDEO and your edited .kas: the video is made again with exactly
    your .kas timing (same opening card, logo, colour and audio as the first time — remembered in
    '... karaoke project.json'), no questions asked. It replaces '... karaoke.mp4' next to the .kas.
    Command line: race.py <video> <edited .kas>
  - NEW (Nov 30): your lyric lines are kept EXACTLY as you wrote them (one row = one .kas row = one screen line,
    no re-splitting or joining). To let Project Race re-break long pasted rows: --split-lines
  - NEW: every video is 1920x1080. Black bars burned into a music video are cut off, and where the
    picture doesn't fill the frame a blurred copy of the video fills it (never black bars).
  - removes punctuation except what lyrics need (don't, anak-anak, f**k)
  - language check (❌ in the LYRICS CHECK): the AI listens to each part of the song
    and warns when it is sung in another language than the lyrics there (e.g. an
    English part with Malay lyrics), with what it heard. Adds 2-3 minutes a song;
    --no-proofread skips it.
  - spelling check (🔍 in the LYRICS CHECK): words the team never used in its finished
    lyrics (.kas and "Singer - Song - Language.txt" files on the Desktop) that are one
    letter away from a common word, e.g. 'ou' -> 'you'. It only suggests; fix the .txt.
    (--listen-check also lets the AI listen and compare: test only, it mishears
     mixed-language songs)


WHAT YOU NEED
  Mac:      Apple Silicon (M1 or newer) recommended, macOS 13 or newer
  Windows:  Windows 10 or 11, 64-bit Intel or AMD PC (not Windows on ARM)
  Both:     about 8 GB free disk space, internet, and your computer login
            password for the first setup
  To check videos: VLC, the free player from videolan.org


ONE-TIME SETUP — MAC (about 20 minutes)
1. Unzip the download. Move the "ProjectRace" folder to your Desktop.
2. Open Terminal (press Cmd + Space, type Terminal, press Enter).
3. Paste this line and press Enter:
       bash ~/Desktop/ProjectRace/ProjectRace.command
4. Setup starts by itself. If it offers to install Homebrew, press Enter and
   type your Mac password when asked (nothing shows while typing; normal).
5. Wait for "== Setup complete ==". It then asks for your first song.
To start Project Race any time after: the same Terminal line as step 3.


ONE-TIME SETUP — WINDOWS (about 25 minutes)
1. Unzip the download (right-click > Extract All). Move the "ProjectRace"
   folder to your Desktop.
2. Open the folder and double-click  ProjectRace.bat
   If Windows shows "Windows protected your PC", click More info > Run anyway.
3. Setup starts by itself and installs Python and ffmpeg with Windows'
   own installer (winget). Click Yes if Windows asks for permission.
4. Wait for "== Setup complete ==". It then asks for your first song.
To start Project Race any time after: double-click ProjectRace.bat.


RACE MODE — MAKE SONGS AROUND THE CLOCK
Race mode runs on one computer day and night and makes every song folder
your team drops into the Inbox, one after another, in 1080p with KTV
left/right audio.

Start it (leave the window open; it restarts itself if anything stops it):
    Mac:      bash ~/Desktop/ProjectRace/RaceMode.command
    Windows:  double-click RaceMode.bat
Keep the computer plugged in (Mac: lid open). It stops the computer sleeping
by itself.

Staff drop ONE FOLDER PER SONG into  ProjectRace/Inbox , named
    Artist - Title - Language          e.g.  Siti Nurhaliza - Cindai - Malay
containing just TWO files: the music video and the lyrics .txt. Don't search
for instrumental or vocal files; add an official 伴奏 / instrumental only if it
came with the video. Add  #blur  to the folder name if the video shows its own
lyrics. Copy the whole folder in one go; Race mode waits 2 minutes after the
last file arrives before starting it.

Finished songs move to  ProjectRace/Done :
    1 Ready            check passed: spot-check, publish, then move the folder
                       into 5 Published
    2 Needs review     ⚠ watch only the flagged times. Short shouts or ad-libs
                       (2–3 s) that look fine: publish. A line really missing:
                       add it to the .txt and drag the folder back into Inbox
    3 Lyrics mismatch  ❌ lyrics are for another version; fix the .txt and drag
                       the folder back into Inbox
    4 Failed           see "process log.txt" in the folder
    5 Published        moved here by staff after publishing

The checklist:  Done/Checklist.html  (open in any browser; it refreshes every
minute) lists every song with its status, lyrics-check note and links to play
the video or open its folder, plus progress towards the target. The same list
is in  Done/Checklist.csv  for Excel or Numbers.
The target and starting library size are in  race_settings.json .

Cloud upload to the outlets (Amazon S3 or Alibaba Cloud OSS):
Race mode can upload every Ready song to one shared cloud library that all
outlets sync from. Open  cloud_settings.json  in the ProjectRace folder (it
appears after Race mode's first start), fill in the bucket, region and access
key from your cloud account, set "enabled": true and restart Race mode.
  - Ready songs upload by themselves, in the background, as
    <Language>/<Artist> - <Title>.mp4 plus a small .json with its details.
  - library.json and library.csv in the cloud always list every song.
  - If staff move a song out of Ready (to Needs review, Lyrics mismatch,
    Failed, or back into Inbox to fix it), it is taken down from the cloud,
    and uploaded again once it's Ready.
  - No internet? Uploads wait and retry every 5 minutes.
  - The checklist shows a Cloud column with the upload time of each song.
  Use an access key that can only upload to and delete from this one bucket.

Sharing with staff on other computers: share the ProjectRace folder over the
office network (Mac: System Settings > General > Sharing > File Sharing), or
keep Inbox and Done in a shared drive folder, so everyone can drop songs in
and open the checklist.


MAKE A SONG
Prepare one folder per song with two files:
    <song>.mp4               the music video (with its sound)
    <song>.txt               the lyrics (plain text, UTF-8)
Optional, only if you already have them:
    <song> - 伴奏.mp3         official instrumental (or "… INSTRUMENTAL.mp3")
    <song> - 原唱.mp3         original singer (or "… VOCAL.mp3")
Lyrics on Mac: paste into TextEdit, Format > Make Plain Text, save.
Lyrics on Windows: paste into Notepad, File > Save As, Encoding: UTF-8.
Credits (作词/作曲/Lyrics by…) and labels ([Chorus], 【副歌】) are removed
automatically.

Start Project Race, then:
1. Drag in the video, press Enter. Drag in the lyrics .txt, press Enter.
   It tells you if it found the 伴奏 / 原唱 files.
2. Audio question: press Enter for KTV left/right.
3. If the music video already shows its own lyrics, type y to blur them.
4. Chinese lyrics: 1 = no pinyin, 2 = pinyin only, 3 = both.
5. Type the title and artist (or press Enter to skip).
6. Wait about 5–10 minutes for a new 4-minute song (longer on older PCs).
7. Read the LYRICS CHECK, then type y to make another song or press Enter
   to close.

You get, next to the video:
    <name> karaoke.mp4            the karaoke video
    <name> karaoke 拼音.mp4        the pinyin version (if chosen)
    <name> karaoke check.txt      the lyrics check result
    <name> karaoke project.json   timing data
    (KTV files are named "Singer - Song Name - Language" from the lyrics file or
     song folder, as in the CLD Knowledge Handbook. The .kas follows handbook 8.4:
     Calibri 100 at X100/Y840 + X-100/Y970 for English/Malay; 方正粗圆 100 at
     X100/Y800 + X-100/Y980 for Chinese/Japanese/Korean/Thai/Tamil; pinyin or
     romanization added; colour male = blue, female = red, duet = green —
     asked in Project Race, or add #female / #duet to a Race mode folder name.)
    <name>.kas                    KTV lyric file, timed word by word (卡拉字幕精灵).
                                  An existing hand-made .kas is never overwritten:
                                  the new one is then "<name> (auto).kas".
    <name> - 1.mp3                original singer (mono 48 kHz 256k)
    <name> - 2.mp3                music only (stereo 44.1 kHz 320k)
                                  (existing 1/2 mp3s are kept; --no-kas skips all three)
    <name> 歌词.ass               lyric file (editable in Aegisub). Named without
                                  "karaoke" so VLC doesn't show it on top of the video.
                                  Edited it? Drag it in instead of the .txt to make
                                  "<name> karaoke edited.mp4" from it.


THE GOLDEN RULE
The lyrics file must contain exactly what is sung in THIS video, in order,
with every repeat written out. Watch out for solo / remix / live versions,
featured artists' verses and "(Chorus x2)" shortcuts.

The LYRICS CHECK at the end tells you if something is off:
  ✎  Project Race fixed the lyrics itself (e.g. left out rows that aren't
     sung); the lyrics it used are saved as "<name> karaoke lyrics used.txt"
  ✔  ready to use
  ❌  the lyrics are for a different version — fix the lyrics file, run again
  ⚠  times worth watching, e.g. singing with no line on screen (a line is
     probably missing) or lines shown over silence


PLAYING AND CHECKING
  VLC: Audio > Stereo Audio Mode > Left = karaoke, Right = original singer.
  Official 伴奏 files often keep backing vocals (和声). That is normal.
  Without an official 伴奏, the music-only side is separated by AI and may
  keep faint traces of the singer. Listen to it on headphones when checking.


LANGUAGES
  Any language works: the lyrics are converted to sounds the timing AI
  understands. Chinese uses its pinyin reading and Japanese its own readings
  (kanji included).
  Tested on real songs: Mandarin, Cantonese, Hokkien, English, Malay.
  Not yet tested on real songs: Tamil, Thai, Hindi, Korean, Japanese,
  Vietnamese and others. Check the first song in a new language carefully.
  Cantonese and Hokkien are matched through Mandarin sounds; check closely.
  Right-to-left scripts (Arabic, Hebrew): the text shows correctly, but the
  colour wipe may run in the wrong direction.
  Pinyin always shows the Mandarin reading: use it for Mandarin songs.


FIXING TIMING
  Re-running the same song reuses the slow AI work, so it takes a minute or
  two plus rendering. To shift the whole song, run race.py directly:
    Mac:      cd ~/Desktop/ProjectRace
              .venv/bin/python race.py "video.mp4" "lyrics.txt" --offset 0.2
    Windows:  cd %USERPROFILE%\Desktop\ProjectRace
              .venv\Scripts\python race.py "video.mp4" "lyrics.txt" --offset 0.2
  0.2 = lyrics 0.2 s later, -0.2 = earlier. Add any other options you used.


MORE OPTIONS (add to the command above)
  --title "…" --artist "…"   opening title card
  --pinyin                    Hanyu Pinyin above Chinese characters
  --cover-subs                blur the music video's own lyrics
  --color "#FF5FA2"           sung colour
  --size 1.2                  lyric size (0.7–1.5)
  --position top              lyrics at the top of the screen
  --layout center             centred lines instead of KTV staggered
  --audio ktv-swap            LEFT = original singer, RIGHT = music
  --audio both                two separate audio tracks (VLC Audio Track menu)
  --max-line 12               shorter screen lines (default 14 Chinese characters)
  --keep-lines                use your lyric rows exactly as written
  --no-fix                    don't leave out unsung rows automatically
  --device mps / cuda         Apple GPU / NVIDIA GPU, if it is slow


TROUBLESHOOTING
  Mac: "Permission denied" / the Mac blocks the file
      Start it with the Terminal line, not by double-clicking.
  Windows: "Windows protected your PC"
      Click More info > Run anyway.
  "This video has no sound"
      Drag in the separate audio file when it asks.
  Setup stopped with a red message
      Take a screenshot of the window and send it for help. Starting Project
      Race again restarts setup safely.
  Only use music and videos our outlets are licensed to play.
