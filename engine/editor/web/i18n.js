// SongHub Studio: English / Chinese switch for the app's own surfaces
// (the tab bar, the Songs/Settings/Help toolbars, the status bar, and the whole
// 制作 Project Race tab). The upstream PolyKara editor and the Settings form it
// builds stay in their own language. Loaded before the other scripts so
// window.I18N is ready; race.js and app.html use it.
"use strict";
(() => {
  const STR = {
    en: {
      // tab bar
      "tab.songs": "Songs", "tab.settings": "Settings", "tab.help": "Help",
      // Songs toolbar
      "songs.add": "Add songs ▾", "songs.subtitles": "Edit subtitles", "songs.play": "Play video",
      "songs.details": "Details", "songs.remove": "Remove", "songs.runall": "▶ Run all steps",
      "songs.runall.title": "Every step for the ticked songs: languages, vocals, lyrics, word timing, on-screen text, the video and the KTV files",
      "songs.status.all": "All statuses", "songs.status.made": "Made (has video)", "songs.status.todo": "Still to make",
      "songs.showlog": "Log", "common.search": "Search",
      // Settings toolbar
      "settings.raw": "Edit the file", "settings.undo": "Undo changes", "settings.save": "Save",
      // Help toolbar
      "help.setup": "Set up tools", "help.check": "Check installation", "help.logout": "Sign out",
      // status bar
      "status.ready": "Ready", "status.stop": "Stop",
      // 制作 tab — static
      "rc.drop": "Drag the <b>MV</b> and the <b>lyrics .txt / .lrc</b> (or a fixed <b>.kas</b>) into this window; a whole song folder works too (several folders = add them all at once).",
      "rc.needWindow": "Use this page inside the <b>SongHub Studio</b> window (double-click SongHub Studio on the Desktop).",
      "rc.sec1": "1. Files", "rc.mv": "MV video", "rc.lyrics": "Lyrics .txt / .lrc / .kas", "rc.ph": "Drag here, or press Choose…",
      "rc.pick": "Choose…", "rc.pickFolder": "Choose folder…", "rc.pickFolder.title": "Pick one or more song folders (each with an MV and lyrics)",
      "rc.batch": "Batch…", "rc.batch.title": "Pick one big folder: a folder per song inside it (MV + lyrics), all added to the list and made one after another",
      "rc.sec2": "2. Opening card (filled in automatically; edit if needed; separate several people with commas)",
      "rc.singer": "Singer", "rc.song": "Song", "rc.lang": "Language", "rc.composer": "Composer", "rc.lyricist": "Lyricist",
      "rc.who": "Made by:", "rc.vtext": "MV's own lyrics under ours:", "rc.vtextBlur": "Blur (default)", "rc.vtextKeep": "Don't blur",
      "rc.vtextRemove": "Remove (local AI, uses the graphics card)",
      "rc.addToList": "＋ Add to list", "rc.clearForm": "Clear form", "rc.stop": "■ Stop", "rc.start": "▶ Start making",
      "rc.listTitle": "Making", "rc.clearDone": "Clear finished",
      "rc.makeTitle": "Make new songs with Project Race (drop the MV and the lyrics)", "rc.makeBtn": "＋ Make songs",
      "rc.col.song": "Song", "rc.col.kind": "Kind", "rc.col.status": "Status", "rc.col.time": "Time",
      "rc.empty": "The list is empty. Drag an MV and lyrics in.", "rc.logTitle": "Making log",
      // 制作 tab — dynamic
      "rc.hint.remake": "Remake: use your edited .kas timing", "rc.hint.ass": "Use the edited .ass; no auto timing",
      "rc.hint.new": "New song: auto timing", "rc.finding": "Looking up singer / composer / lyricist…",
      "rc.added": "Added {n} to the list", "rc.scanning": "Scanning for song folders…",
      "rc.batchNone": "No songs to make in this folder.", "rc.batchDone": "{n} already made",
      "rc.batchMissing": "missing MV or lyrics: {names}", "rc.batchSkipDone": "already made, skipped: {n}",
      "rc.batchSkipMissing": "missing MV or lyrics, skipped: {names}",
      "rc.batchConfirm": "Found {n} song(s) to make.\n{note}\n\nAdd them all and start now? (made by: {maker}; the PC won't sleep while making)",
      "rc.batchAdding": "Adding {n} song(s) (each looks up composer / lyricist online)…",
      "rc.batchStarted": "Batch: {n} added to the list, making started.",
      "rc.needFiles": "Add an MV and lyrics first.", "rc.dropMissed": "Some dropped files did not come through: {names}. Drop them again, or use Choose.", "rc.stopConfirm": "Stop the song being made? (it will need remaking)",
      "rc.notInList": "This song isn't in the song list yet.", "rc.noneToMake": "No songs to make. Drag an MV and lyrics in first.",
      "rc.edit": "✏ Edit", "rc.edit.title": "Edit in the subtitle editor (SAYATOO-style)",
      "rc.folder": "Folder", "rc.check": "check", "rc.del": "✕", "rc.del.title": "Remove from the list",
      "rc.min": "{n} min", "rc.noFolder": "Folder not found.",
      "rc.noCheck": "This song has no check file (not finished yet, or remade from a .kas).",
      "rc.makingNow": "This song is being made; press Stop first.",
      "rc.remade": "Remade: {label} — {status}",
      // 制作 list statuses that come from the backend (mapped from Chinese)
      "rc.st.waiting": "Waiting", "rc.st.making": "Making…", "rc.st.done": "✔ Done",
      "rc.st.checkPrefix": "⚠ Done — please check: ", "rc.st.failPrefix": "✖ Failed ",
      "rc.st.stopped": "■ Stopped", "rc.st.stoppedClosed": "■ Stopped (app was closed)",
      "rc.st.notStarted": "Not started. About 10–20 min per song.",
      "rc.st.allDone": "All done: ✔ {ok}   ⚠ {warn}   ✖ {bad}",
      "rc.st.rendering": "rendering", "rc.st.minElapsed": "[{m} min] {label}: {text}",
      "rc.st.noCredits": "no composer / lyricist", "rc.st.mismatch": "lyrics may not match — see the check file",
      "rc.kind.new": "New", "rc.kind.remake": "Remake",
      // messages the backend (studio.py / race_jobs.py) returns to the 制作 tab
      "msg.allDonePrefix": "All done: ", "msg.seeLog": "(see the making log)",
      "msg.needMv": "Add an MV video first.", "msg.needLyrics": "Add the lyrics .txt (or an edited .kas) first.",
      "msg.folderNeeds": "needs an MV and lyrics .txt (or .kas) in the folder",
      "msg.kaxFile": "this is a SAYATOO (卡拉字幕精灵) .kax project file — export it as KAS in SAYATOO (File → Export → KAS)",
      "msg.unknownFile": "Unknown file: ", "msg.autofillFail": "auto-fill failed",
      // LRC, QC, SAYATOO (Dec 2026)
      "rc.hint.lrc": "New song: lyrics from the LRC (put in time order, repeats written out), auto timing",
      "songs.status.qcTodo": "QC not done", "songs.status.qcDone": "QC done",
      "qc.head.title": "Tick a song once you have checked it (the date is kept; the tick is taken off when the video is made again)",
      "qc.tick": "Tick once this song is checked", "qc.doneAt": "QC done: {at}",
      "songs.sayatoo": "Fix in SAYATOO", "songs.sayatoo.title": "Open the ticked song in 卡拉字幕精灵 (SAYATOO) to fix it",
      "songs.syRemake": "🔁 Remake from SAYATOO", "songs.syRemake.title": "After exporting KAS in SAYATOO: make the video again from it",
      "sy.open": "Fix in SAYATOO", "sy.open.title": "Open this song's .kas in 卡拉字幕精灵 (SAYATOO) to fix it",
      "sy.remake": "🔁 Fixed in SAYATOO — remake video", "sy.remake.title": "Make the video again from the .kas exported in SAYATOO (same intro, logo, colours, audio)",
      "sy.studioOnly": "This only works inside SongHub Studio.",
      "sy.alreadyOpen": "SAYATOO is already open:\n{titles}\n\nIf you changed that song, export it as KAS in SAYATOO first, then press OK.",
      "sy.opening": "SAYATOO is opening the lyrics:\n{kas}\n\n",
      "sy.noVideo": "⚠ This song's video is gone (moved or deleted):\n{video}\nDrag a video into SAYATOO yourself.",
      "sy.dragVideo": "Drag the video into SAYATOO yourself:\n{video}\n(the path is copied — you can paste it)",
      "sy.badCodec": "\n⚠ This video is {codec}; SAYATOO may not play it. Remake the video to get the (无字幕) video (H.264) and use that.",
      "sy.howExport": "\n\nWhen done, in SAYATOO use File → Export → KAS (not “Save”: Save only writes SAYATOO's own .kax), into the song folder or onto the Desktop, same name.",
      "sy.ifNotOpen": "\nThen press “🔁 Fixed in SAYATOO — remake video” here. If SAYATOO didn't open the song: press Folder and drag the .kas into SAYATOO.",
      "sy.songsThen": "\nThen come back, tick this song and press “🔁 Fixed in SAYATOO — remake video”.",
      "sy.remaking": "Remaking the video from {kas} (fixed in SAYATOO); progress in the list below.",
      "sy.songsRemaking": "Remaking the video from the .kas exported in SAYATOO:\n{kas}\n\nProgress: the Project Race tab.",
    },
    zh: {
      "tab.songs": "制作 · 歌曲", "tab.settings": "设置", "tab.help": "帮助",
      "songs.add": "添加歌曲 ▾", "songs.subtitles": "编辑字幕", "songs.play": "播放视频",
      "songs.details": "详情", "songs.remove": "移除", "songs.runall": "▶ 运行全部步骤",
      "songs.runall.title": "对勾选的歌曲运行每一步：语言、人声、歌词、逐字 timing、画面文字、视频和 KTV 文件",
      "songs.status.all": "全部状态", "songs.status.made": "已完成（有视频）", "songs.status.todo": "待制作",
      "songs.showlog": "日志", "common.search": "搜索",
      "settings.raw": "编辑文件", "settings.undo": "撤销更改", "settings.save": "保存",
      "help.setup": "安装工具", "help.check": "检查安装", "help.logout": "退出登录",
      "status.ready": "就绪", "status.stop": "停止",
      "rc.drop": "把 <b>MV</b> 和 <b>歌词 .txt / .lrc</b>（或改好的 <b>.kas</b>）拖进这个窗口，也可以拖整个歌曲文件夹（几个文件夹 = 一次加入列表）",
      "rc.needWindow": "这一页要在 <b>SongHub Studio</b> 的窗口里用（双击桌面上的 SongHub Studio）。",
      "rc.sec1": "1. 文件", "rc.mv": "MV 影片", "rc.lyrics": "歌词 .txt / .lrc / .kas", "rc.ph": "拖进来，或按「选择…」",
      "rc.pick": "选择…", "rc.pickFolder": "选文件夹…", "rc.pickFolder.title": "选一个或几个歌曲文件夹（里面有 MV 和歌词）",
      "rc.batch": "批量…", "rc.batch.title": "选一个大文件夹：里面每首歌一个文件夹（MV + 歌词），全部加入列表，一首接一首做",
      "rc.sec2": "2. 抬头文字（自动填好，可以改；几个人用逗号 , 隔开）",
      "rc.singer": "歌星 Singer", "rc.song": "歌名 Song", "rc.lang": "语言", "rc.composer": "作曲 Composer", "rc.lyricist": "作词 Lyricist",
      "rc.who": "谁制作：", "rc.vtext": "原 MV 自带的字幕（挡到我们字幕的）：", "rc.vtextBlur": "模糊（默认）", "rc.vtextKeep": "不模糊",
      "rc.vtextRemove": "去除（本机 AI，较耗显卡）",
      "rc.addToList": "＋ 加入列表", "rc.clearForm": "清空表格", "rc.stop": "■ 停止", "rc.start": "▶ 开始制作",
      "rc.listTitle": "制作中", "rc.clearDone": "清除做好的",
      "rc.makeTitle": "用 Project Race 制作新歌（拖进 MV 和歌词）", "rc.makeBtn": "＋ 制作新歌",
      "rc.col.song": "歌曲", "rc.col.kind": "类型", "rc.col.status": "状态", "rc.col.time": "时间",
      "rc.empty": "列表是空的。把 MV 和歌词拖进来。", "rc.logTitle": "制作记录",
      "rc.hint.remake": "重做：照你改好的 .kas timing 制作", "rc.hint.ass": "用改好的 .ass，不自动对 timing",
      "rc.hint.new": "新歌：自动对 timing", "rc.finding": "正在找歌星 / 作曲 / 作词…",
      "rc.added": "加入列表：{n} 首", "rc.scanning": "正在找歌曲文件夹…",
      "rc.batchNone": "这个文件夹里找不到要做的歌。", "rc.batchDone": "{n} 首已经做过",
      "rc.batchMissing": "缺 MV 或歌词：{names}", "rc.batchSkipDone": "已经做过、跳过：{n} 首",
      "rc.batchSkipMissing": "缺 MV 或歌词、跳过：{names}",
      "rc.batchConfirm": "找到 {n} 首要做的歌。\n{note}\n\n全部加入列表，现在开始做？（谁制作：{maker}；做的时候电脑不会睡眠）",
      "rc.batchAdding": "正在加入 {n} 首（每首会上网找作曲 / 作词）…",
      "rc.batchStarted": "批量：{n} 首加入列表，开始制作。",
      "rc.needFiles": "请先放 MV 影片和歌词。", "rc.dropMissed": "有文件没拖进来：{names}。请再拖一次，或按「选择」。", "rc.stopConfirm": "停止正在制作的歌？（这首要重新做）",
      "rc.notInList": "PolyKara 的歌曲列表里还没有这首歌。", "rc.noneToMake": "列表里没有要做的歌。先把 MV 和歌词拖进来。",
      "rc.edit": "✏ 修改", "rc.edit.title": "在字幕编辑器里修改（像 SAYATOO）",
      "rc.folder": "文件夹", "rc.check": "check", "rc.del": "✕", "rc.del.title": "从列表删除",
      "rc.min": "{n} 分钟", "rc.noFolder": "找不到这个文件夹。",
      "rc.noCheck": "这首歌没有 check 文件（还没做好，或是用 .kas 重做的）。",
      "rc.makingNow": "这首歌正在制作，先按「停止」。",
      "rc.remade": "重做好了：{label} — {status}",
      "rc.st.waiting": "等待中", "rc.st.making": "制作中…", "rc.st.done": "✔ 完成",
      "rc.st.checkPrefix": "⚠ 做好了，请检查：", "rc.st.failPrefix": "✖ 失败 ",
      "rc.st.stopped": "■ 停止了", "rc.st.stoppedClosed": "■ 停止了（App 关掉了）",
      "rc.st.notStarted": "还没开始。一首歌大约 10–20 分钟。",
      "rc.st.allDone": "全部做完：✔ {ok}   ⚠ {warn}   ✖ {bad}",
      "rc.st.rendering": "出片中", "rc.st.minElapsed": "[{m} 分钟] {label}：{text}",
      "rc.st.noCredits": "没有作曲／作词", "rc.st.mismatch": "歌词可能对不上，请看 check 文件",
      "rc.kind.new": "新歌", "rc.kind.remake": "重做",
      "msg.allDonePrefix": "全部做完：", "msg.seeLog": "（看制作记录）",
      "msg.needMv": "请先放 MV 影片。", "msg.needLyrics": "请先放歌词 .txt（或改好的 .kas）。",
      "msg.folderNeeds": "文件夹里要有 MV 和 歌词 .txt（或 .kas）",
      "msg.kaxFile": "这是 卡拉字幕精灵 的项目文件（.kax），请在 SAYATOO 用 文件 → 导出 → KAS",
      "msg.unknownFile": "不认识这个文件：", "msg.autofillFail": "自动填写失败",
      "rc.hint.lrc": "新歌：用 LRC 的歌词（照时间排好，重复段自动写开），自动对 timing",
      "songs.status.qcTodo": "QC 还没做", "songs.status.qcDone": "QC 做好了",
      "qc.head.title": "检查好这首歌后打勾（会记住日期；视频重做后勾会自动拿掉）",
      "qc.tick": "检查好这首歌后打勾", "qc.doneAt": "QC 做好了：{at}",
      "songs.sayatoo": "用 SAYATOO 修改", "songs.sayatoo.title": "用 卡拉字幕精灵（SAYATOO）打开选好的歌来修改",
      "songs.syRemake": "🔁 SAYATOO 改好了，重做视频", "songs.syRemake.title": "在 SAYATOO 导出 KAS 后按这个：照它重做视频",
      "sy.open": "用 SAYATOO 修改", "sy.open.title": "用 卡拉字幕精灵（SAYATOO）打开这首歌的 .kas 来修改",
      "sy.remake": "🔁 SAYATOO 改好了，重做视频", "sy.remake.title": "照 SAYATOO 导出的 .kas 重做视频（片头、Logo、颜色、音轨跟第一次一样）",
      "sy.studioOnly": "这个功能只在 SongHub Studio 里面有。",
      "sy.alreadyOpen": "SAYATOO 已经开着：\n{titles}\n\n如果那首歌有改过，请先到 SAYATOO 导出 KAS，再按确定。",
      "sy.opening": "SAYATOO 正在打开歌词：\n{kas}\n\n",
      "sy.noVideo": "⚠ 找不到这首歌的视频（被移走或删掉）：\n{video}\n请自己把视频拖进 SAYATOO。",
      "sy.dragVideo": "视频要自己拖进 SAYATOO：\n{video}\n（路径已经复制好了，可以直接贴上）",
      "sy.badCodec": "\n⚠ 这个视频是 {codec} 格式，SAYATOO 可能播不了。按「重做视频」会做出 (无字幕) 视频（H.264），用那个。",
      "sy.howExport": "\n\n改好后在 SAYATOO 用 文件 → 导出 → KAS（不是“保存”：保存只会存成 SAYATOO 自己的 .kax），存到歌的文件夹或桌面，名字不要改。",
      "sy.ifNotOpen": "\n回到这里按「🔁 SAYATOO 改好了，重做视频」。如果 SAYATOO 没有打开这首歌：按「文件夹」，把 .kas 拖进 SAYATOO。",
      "sy.songsThen": "\n然后回到这里，选这首歌，按「🔁 SAYATOO 改好了，重做视频」。",
      "sy.remaking": "照 SAYATOO 改好的 {kas} 重做视频，进度在下面的列表。",
      "sy.songsRemaking": "开始照 SAYATOO 导出的 .kas 重做视频：\n{kas}\n\n进度在「制作 Project Race」页。",
    },
  };

  // Backend 制作 statuses are written in Chinese (race_jobs.py); in English mode,
  // translate the known whole phrases and prefixes, then the warning fragments.
  const STATUS_PHRASES = ["rc.st.stoppedClosed", "rc.st.waiting", "rc.st.making", "rc.st.done",
    "rc.st.notStarted", "rc.st.stopped"];
  const STATUS_PREFIXES = ["rc.st.checkPrefix", "rc.st.failPrefix"];
  const FRAGMENTS = ["rc.st.noCredits", "rc.st.mismatch", "rc.st.rendering",
    "msg.allDonePrefix", "msg.seeLog", "msg.needMv", "msg.needLyrics", "msg.folderNeeds",
    "msg.kaxFile", "msg.unknownFile", "msg.autofillFail"];

  let lang = "en";
  try { const saved = localStorage.getItem("prs.lang"); if (saved === "en" || saved === "zh") lang = saved; } catch (_) { /* no storage */ }
  const listeners = new Set();

  function t(key, vars) {
    let s = (STR[lang] && STR[lang][key] != null) ? STR[lang][key] : (STR.en[key] != null ? STR.en[key] : key);
    if (vars) for (const k of Object.keys(vars)) s = s.split("{" + k + "}").join(String(vars[k]));
    return s;
  }

  /** A backend 制作 status string, shown in the current language (best effort). */
  function status(text) {
    if (lang === "zh" || !text) return text;
    for (const key of STATUS_PHRASES) if (text === STR.zh[key]) return STR.en[key];
    let out = text;
    for (const key of STATUS_PREFIXES) if (out.startsWith(STR.zh[key])) { out = STR.en[key] + out.slice(STR.zh[key].length); break; }
    for (const key of FRAGMENTS) out = out.split(STR.zh[key]).join(STR.en[key]);
    out = out.split("分钟").join("min");
    return out;
  }

  function apply(root) {
    root = root || document;
    root.querySelectorAll("[data-i18n]").forEach((el) => { el.textContent = t(el.dataset.i18n); });
    root.querySelectorAll("[data-i18n-html]").forEach((el) => { el.innerHTML = t(el.dataset.i18nHtml); });
    root.querySelectorAll("[data-i18n-ph]").forEach((el) => { el.placeholder = t(el.dataset.i18nPh); });
    root.querySelectorAll("[data-i18n-title]").forEach((el) => { el.title = t(el.dataset.i18nTitle); });
    document.documentElement.lang = lang === "zh" ? "zh" : "en";
  }

  function setLang(next) {
    if ((next !== "en" && next !== "zh") || next === lang) { updateToggle(); return; }
    lang = next;
    try { localStorage.setItem("prs.lang", lang); } catch (_) { /* no storage */ }
    apply(document);
    updateToggle();
    listeners.forEach((fn) => { try { fn(lang); } catch (_) { /* a listener failed */ } });
  }

  function updateToggle() {
    document.querySelectorAll("#lang-toggle [data-lang]").forEach((b) => b.classList.toggle("on", b.dataset.lang === lang));
  }

  function mountToggle() {
    const tabs = document.getElementById("tabs");
    if (!tabs || document.getElementById("lang-toggle")) return;
    const box = document.createElement("div");
    box.id = "lang-toggle";
    box.innerHTML = `<button type="button" data-lang="en" title="English">EN</button><button type="button" data-lang="zh" title="中文">中文</button>`;
    box.addEventListener("click", (event) => { const b = event.target.closest("[data-lang]"); if (b) { event.stopPropagation(); setLang(b.dataset.lang); } });
    tabs.appendChild(box);
    updateToggle();
  }

  window.I18N = { t, status, apply, setLang, onChange: (fn) => listeners.add(fn), get lang() { return lang; } };

  function init() { mountToggle(); apply(document); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
