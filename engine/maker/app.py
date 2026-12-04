#!/usr/bin/env python3
"""
Project Race — App (a window instead of the PowerShell questions).

Drag the MV and the lyrics .txt (or the .kas you fixed in SAYATOO) into the window, check the opening card
(singer / song / composer / lyricist are filled in by themselves), choose who made it, press 开始制作.
Several songs can wait in the list and are made one after another. Underneath it runs the same race.py
with the same settings as ProjectRace.bat (1080p, Track 1 vocal / Track 2 instrumental, auto singer, ...).
"""
import json, os, queue, re, subprocess, sys, threading, time
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import race                                                    # only its small helpers (names, look-ups)
import polykara_link                                           # TESTING: fix a finished song in PolyKara's editor

PY = HERE / ".venv" / "Scripts" / "python.exe"
if not PY.exists():
    PY = Path(sys.executable.replace("pythonw.exe", "python.exe"))
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi", ".mpg", ".mpeg", ".ts", ".flv"}
LYR_EXT = {".txt", ".lrc", ".kas", ".ass"}
AUDIO_EXT = {".mp3", ".m4a", ".wav", ".aac", ".flac"}
MAKERS = [("1", "XIAO QING"), ("2", "XIAO JIN"), ("3", "XIAO TIAN")]
MAKER_FILE = HERE / "work" / "last_maker.txt"
NOWIN = 0x08000000 if os.name == "nt" else 0                  # CREATE_NO_WINDOW: no black window pops up


# ------------------------------------------------------------------ drag & drop from Explorer (Windows)
def accept_drops(widget, on_files):
    """Files / folders dropped on the window -> on_files([paths]). Plain Windows API, nothing to install."""
    if os.name != "nt":
        return False
    import ctypes
    from ctypes import wintypes
    u32, sh = ctypes.windll.user32, ctypes.windll.shell32
    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    u32.GetWindowLongPtrW.restype = ctypes.c_void_p
    u32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    u32.SetWindowLongPtrW.restype = ctypes.c_void_p
    u32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
    u32.CallWindowProcW.restype = LRESULT
    u32.CallWindowProcW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    sh.DragQueryFileW.restype = wintypes.UINT
    sh.DragQueryFileW.argtypes = [wintypes.WPARAM, wintypes.UINT, ctypes.c_wchar_p, wintypes.UINT]
    sh.DragFinish.argtypes = [wintypes.WPARAM]
    sh.DragAcceptFiles.argtypes = [wintypes.HWND, wintypes.BOOL]
    GWLP_WNDPROC, WM_DROPFILES = -4, 0x0233
    hwnd = widget.winfo_id()
    old = u32.GetWindowLongPtrW(hwnd, GWLP_WNDPROC)

    def proc(h, msg, wp, lp):
        if msg == WM_DROPFILES:
            files = []
            for i in range(sh.DragQueryFileW(wp, 0xFFFFFFFF, None, 0)):
                n = sh.DragQueryFileW(wp, i, None, 0) + 1
                buf = ctypes.create_unicode_buffer(n)
                sh.DragQueryFileW(wp, i, buf, n)
                files.append(buf.value)
            sh.DragFinish(wp)
            try:
                on_files(files)
            except Exception as ex:
                print("drop:", ex)
            return 0
        return u32.CallWindowProcW(old, h, msg, wp, lp)

    widget._drop_proc = WNDPROC(proc)                          # kept alive with the window
    sh.DragAcceptFiles(hwnd, True)
    u32.SetWindowLongPtrW(hwnd, GWLP_WNDPROC, ctypes.cast(widget._drop_proc, ctypes.c_void_p))
    return True


# ------------------------------------------------------------------ what the opening card will say
def guess_card(video, lyr):
    """(singer, song, language, composer, lyricist, note) for the form, from the same rules race.py uses."""
    video, lyr = Path(video), Path(lyr)
    lines = []
    try:
        if lyr.suffix.lower() == ".kas":
            lines = [l["text"] for l in race.kas_to_lines(lyr)]
        else:
            lines = race.read_lyrics(lyr)
    except (Exception, SystemExit):
        pass
    name = ""
    comp = lyri = ""
    if lyr.suffix.lower() == ".kas":                           # a re-make: what the first time used
        for rj in sorted((HERE / "work").glob("*/remake.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                r_ = json.loads(rj.read_text(encoding="utf-8"))
            except Exception:
                continue
            if Path(r_.get("video", "")).stem == video.stem or Path(r_.get("outdir", "")) == lyr.parent:
                name, comp, lyri = r_.get("name", ""), r_.get("composer", ""), r_.get("lyricist", "")
                break
    if not race.NAME_RE.fullmatch(name or ""):
        try:
            name = race.delivery_name(video, lyr, lines)
        except Exception:
            name = video.stem
    parts = [p.strip() for p in re.split(r"\s+[-–]\s+", name or "")]
    singer, song, lang = (parts + ["", "", ""])[:3] if len(parts) >= 3 else ("", name, "")
    if not lang:
        lang = race.lyrics_language_name(lines) or ""
    if lyr.suffix.lower() != ".kas":
        cr = race.read_credits(lyr)
        comp, lyri = comp or cr.get("composer", ""), lyri or cr.get("lyricist", "")
    note = ""
    if (not comp or not lyri) and singer and song:
        try:
            sc = race.song_credits(singer, race.title_and_feat(song)[0])
            comp, lyri = comp or sc.get("composer", ""), lyri or sc.get("lyricist", "")
            note = "作曲作词：网上找到了" if sc else "网上找不到作曲／作词，请自己填上（不知道可以空着）"
        except Exception:
            note = "没有网络，找不到作曲／作词，请自己填上"
    return singer, song.upper(), lang, comp, lyri, note


def find_pair(folder):
    """A song folder -> (video, lyrics): the biggest video that is not a karaoke one; lyrics: a .txt, else an
    .lrc (Studio, Dec 2026), else the .kas (a finished song)."""
    folder = Path(folder)
    vids = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXT
            and not re.search(r" karaoke|\(无字幕\)", p.stem)]
    if not vids:
        return None, None
    v = max(vids, key=lambda p: p.stat().st_size)
    kas = sorted(folder.glob("*.kas"), key=lambda p: p.stat().st_mtime, reverse=True)
    for ext in ("*.txt", "*.lrc"):
        lyr = [p for p in folder.glob(ext) if not re.search(r"karaoke check|lyrics used|制作记录|log", p.name, re.I)]
        if lyr:
            same = [p for p in lyr if p.stem == v.stem]
            return v, (same[0] if same else max(lyr, key=lambda p: p.stat().st_size))
    return v, (kas[0] if kas else None)


# ------------------------------------------------------------------ the window
class App:
    def __init__(self, root):
        self.root = root
        root.title("Project Race 单曲 · 测试版 (PolyKara)")
        root.geometry("980x780")
        root.minsize(860, 640)
        try:
            root.iconbitmap(default=str(HERE / "branding" / "project_race.ico"))   # also message boxes / dialogs
        except Exception:
            pass
        self.jobs = []                                         # dicts: video, lyr, name, ..., status, out
        self.running = False
        self.proc = None
        self.msgs = queue.Queue()
        self.guess_id = 0
        st = ttk.Style()
        try:
            st.theme_use("vista")
        except Exception:
            pass
        big = ("Microsoft YaHei UI", 10)
        st.configure(".", font=big)
        st.configure("Big.TButton", font=("Microsoft YaHei UI", 12, "bold"), padding=8)
        st.configure("Head.TLabel", font=("Microsoft YaHei UI", 15, "bold"))
        st.configure("Note.TLabel", foreground="#b45309")
        st.configure("Treeview", rowheight=26)

        pad = dict(padx=10, pady=4)
        top = ttk.Frame(root)
        top.pack(fill="x", **pad)
        ttk.Label(top, text="PROJECT RACE 单曲 · 测试版", style="Head.TLabel").pack(side="left")
        ttk.Label(top, text="   把 MV 和 歌词 .txt（或改好的 .kas）拖进这个窗口，也可以把整个歌曲文件夹拖进来").pack(side="left")

        f = ttk.LabelFrame(root, text=" 1. 文件 ")
        f.pack(fill="x", **pad)
        self.v_video, self.v_lyr = tk.StringVar(), tk.StringVar()
        for r, (lab, var, cmd) in enumerate([("MV 影片", self.v_video, self.pick_video),
                                            ("歌词 .txt / .kas", self.v_lyr, self.pick_lyr)]):
            ttk.Label(f, text=lab, width=14).grid(row=r, column=0, sticky="w", padx=6, pady=3)
            ttk.Entry(f, textvariable=var).grid(row=r, column=1, sticky="ew", pady=3)
            ttk.Button(f, text="选择…", command=cmd).grid(row=r, column=2, padx=6)
        f.columnconfigure(1, weight=1)
        self.v_kind = tk.StringVar(value="")
        ttk.Label(f, textvariable=self.v_kind, foreground="#2563eb").grid(row=2, column=1, sticky="w")

        c = ttk.LabelFrame(root, text=" 2. 抬头文字（自动填好，可以改） ")
        c.pack(fill="x", **pad)
        self.v = {k: tk.StringVar() for k in ("singer", "song", "lang", "composer", "lyricist")}
        labs = [("歌星 Singer", "singer"), ("歌名 Song", "song"), ("语言", "lang"),
                ("作曲 Composer", "composer"), ("作词 Lyricist", "lyricist")]
        for i, (lab, k) in enumerate(labs):
            r, col = (0, i * 2) if i < 3 else (1, (i - 3) * 2)
            ttk.Label(c, text=lab).grid(row=r, column=col, sticky="w", padx=6, pady=3)
            ttk.Entry(c, textvariable=self.v[k], width=(12 if k == "lang" else 30)).grid(
                row=r, column=col + 1, sticky="ew", padx=(0, 8), pady=3, columnspan=(3 if k == "lyricist" else 1))
        c.columnconfigure(1, weight=1)
        c.columnconfigure(3, weight=1)
        self.v_note = tk.StringVar()
        ttk.Label(c, textvariable=self.v_note, style="Note.TLabel").grid(row=2, column=0, columnspan=6, sticky="w", padx=6)
        ttk.Label(c, text="几个人用逗号 , 隔开，会自动变成「、」", foreground="#6b7280").grid(
            row=3, column=0, columnspan=6, sticky="w", padx=6, pady=(0, 4))

        o = ttk.LabelFrame(root, text=" 3. 选项 ")
        o.pack(fill="x", **pad)
        ttk.Label(o, text="谁制作：").pack(side="left", padx=6)
        last = ""
        try:
            last = MAKER_FILE.read_text().strip()
        except Exception:
            pass
        self.v_maker = tk.StringVar(value=last if last in "123" and last else "1")
        for k, n in MAKERS:
            ttk.Radiobutton(o, text=n, value=k, variable=self.v_maker).pack(side="left", padx=4)
        self.v_cover = tk.BooleanVar(value=False)
        ttk.Checkbutton(o, text="原 MV 有自己的歌词字幕（模糊掉）", variable=self.v_cover).pack(side="left", padx=20)

        b = ttk.Frame(root)
        b.pack(fill="x", **pad)
        ttk.Button(b, text="＋ 加入列表", command=self.add_job).pack(side="left")
        ttk.Button(b, text="清空表格", command=self.clear_form).pack(side="left", padx=6)
        self.btn_start = ttk.Button(b, text="▶ 开始制作", style="Big.TButton", command=self.start)
        self.btn_start.pack(side="right")
        self.btn_stop = ttk.Button(b, text="■ 停止", command=self.stop, state="disabled")
        self.btn_stop.pack(side="right", padx=6)

        l = ttk.LabelFrame(root, text=" 歌曲列表 ")
        l.pack(fill="both", expand=True, **pad)
        cols = ("song", "kind", "status", "time")
        self.tree = ttk.Treeview(l, columns=cols, show="headings", height=6, selectmode="browse")
        for k, t_, w in (("song", "歌曲", 470), ("kind", "类型", 80), ("status", "状态", 220), ("time", "时间", 80)):
            self.tree.heading(k, text=t_)
            self.tree.column(k, width=w, anchor="w")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.tag_configure("ok", foreground="#15803d")
        self.tree.tag_configure("warn", foreground="#b45309")
        self.tree.tag_configure("bad", foreground="#b91c1c")
        side = ttk.Frame(l)
        side.pack(side="left", fill="y", padx=6)
        ttk.Button(side, text="打开文件夹", command=self.open_folder).pack(fill="x", pady=2)
        ttk.Button(side, text="打开 check 文件", command=self.open_check).pack(fill="x", pady=2)
        ttk.Button(side, text="从列表删除", command=self.remove_job).pack(fill="x", pady=2)
        ttk.Separator(side).pack(fill="x", pady=6)
        ttk.Label(side, text="做好后有问题：", foreground="#2563eb").pack(anchor="w")
        ttk.Button(side, text="✏ 1. 在 PolyKara 修改", command=self.edit_in_polykara).pack(fill="x", pady=2)
        ttk.Button(side, text="🔁 2. 拿回修改，重做视频", command=self.remake_from_polykara).pack(fill="x", pady=2)
        self.tree.bind("<Double-1>", lambda e: self.open_folder())

        p = ttk.Frame(root)
        p.pack(fill="x", **pad)
        self.pb = ttk.Progressbar(p, mode="indeterminate")
        self.pb.pack(fill="x")
        self.v_step = tk.StringVar(value="还没开始。一首歌大约 10–20 分钟。")
        ttk.Label(p, textvariable=self.v_step).pack(anchor="w", pady=(4, 0))

        lg = ttk.LabelFrame(root, text=" 制作记录 ")
        lg.pack(fill="both", expand=False, **pad)
        self.log = tk.Text(lg, height=8, wrap="word", font=("Consolas", 9), bg="#f8fafc")
        sb = ttk.Scrollbar(lg, command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set, state="disabled")
        self.log.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        for var in (self.v_video, self.v_lyr):
            var.trace_add("write", lambda *a: self.files_changed())
        root.after(150, lambda: accept_drops(root, self.dropped))
        root.after(200, self.pump)
        root.protocol("WM_DELETE_WINDOW", self.close)
        for a in sys.argv[1:]:                                 # files dropped on the desktop icon
            root.after(300, lambda a=a: self.dropped([a]))

    # ---------------------------------------------------------- files in
    def pick_video(self):
        p = filedialog.askopenfilename(title="选择 MV 影片",
                                       filetypes=[("影片", " ".join("*" + e for e in sorted(VIDEO_EXT))), ("全部", "*.*")])
        if p:
            self.v_video.set(p)

    def pick_lyr(self):
        p = filedialog.askopenfilename(title="选择歌词 .txt 或改好的 .kas",
                                       filetypes=[("歌词 / KAS", "*.txt *.kas *.lrc *.ass"), ("全部", "*.*")])
        if p:
            self.v_lyr.set(p)

    def dropped(self, files):
        folders = [Path(f) for f in files if Path(f).is_dir()]
        loose = [Path(f) for f in files if Path(f).is_file()]
        if len(folders) > 1 or (folders and loose):
            n = 0
            for d in folders:                                  # several song folders: straight into the list
                v, t = find_pair(d)
                if v and t:
                    self.add_job_for(v, t, *guess_card(v, t))
                    n += 1
                else:
                    self.say(f"✖ {d.name}: 文件夹里要有 MV 和 歌词 .txt（或 .kas）")
            self.say(f"加入列表：{n} 首")
            return
        if folders:
            v, t = find_pair(folders[0])
            if not v:
                messagebox.showwarning("Project Race 单曲", "这个文件夹里没有 MV 影片。")
                return
            self.v_video.set(str(v))
            if t:
                self.v_lyr.set(str(t))
            return
        for f in loose:
            ext = f.suffix.lower()
            if ext in VIDEO_EXT:
                self.v_video.set(str(f))
            elif ext in LYR_EXT:
                self.v_lyr.set(str(f))
            elif ext == ".kax":
                messagebox.showwarning("Project Race 单曲", "这是 卡拉字幕精灵 的项目文件（.kax），读不了。\n"
                                                       "请在 SAYATOO 里另存 / 导出成 .kas，再拖 .kas 进来。")
            else:
                messagebox.showwarning("Project Race 单曲", f"不认识这个文件：{f.name}\n要 MV 影片，和歌词 .txt 或 .kas。")

    def files_changed(self):
        v, t = self.v_video.get().strip().strip('"'), self.v_lyr.get().strip().strip('"')
        kind = ""
        if t:
            kind = "重做：照你改好的 .kas timing 制作" if t.lower().endswith(".kas") else \
                   "用改好的 .ass，不自动对 timing" if t.lower().endswith(".ass") else "新歌：自动对 timing"
        self.v_kind.set(kind)
        if not (v and t and Path(v).is_file() and Path(t).is_file()):
            return
        self.guess_id += 1
        gid = self.guess_id
        self.v_note.set("正在找歌星 / 作曲 / 作词…")

        def work():
            try:
                g = guess_card(v, t)
            except Exception as ex:
                g = ("", "", "", "", "", f"(自动填写失败：{ex})")
            self.msgs.put(("guess", gid, g))
        threading.Thread(target=work, daemon=True).start()

    def fill(self, g):
        singer, song, lang, comp, lyri, note = g
        for k, val in zip(("singer", "song", "lang", "composer", "lyricist"), (singer, song, lang, comp, lyri)):
            self.v[k].set(val or "")
        self.v_note.set(note)

    def clear_form(self):
        for var in [self.v_video, self.v_lyr, self.v_note, self.v_kind] + list(self.v.values()):
            var.set("")

    # ---------------------------------------------------------- list
    def add_job(self, quiet=False):
        v, t = self.v_video.get().strip().strip('"'), self.v_lyr.get().strip().strip('"')
        if not v or not Path(v).is_file():
            if not quiet:
                messagebox.showwarning("Project Race 单曲", "请先放 MV 影片。")
            return False
        if not t or not Path(t).is_file():
            if not quiet:
                messagebox.showwarning("Project Race 单曲", "请先放歌词 .txt（或改好的 .kas）。")
            return False
        self.add_job_for(Path(v), Path(t), self.v["singer"].get(), self.v["song"].get(), self.v["lang"].get(),
                         self.v["composer"].get(), self.v["lyricist"].get(), "")
        self.clear_form()
        return True

    def add_job_for(self, v, t, singer, song, lang, comp, lyri, note=""):
        j = dict(video=str(v), lyr=str(t), singer=singer.strip(), song=song.strip(), lang=lang.strip(),
                 composer=race.credit_names(comp), lyricist=race.credit_names(lyri), maker=self.v_maker.get(),
                 cover=self.v_cover.get(), status="等待中", out="", check="", secs=0)
        j["kind"] = "重做" if t.suffix.lower() == ".kas" else "新歌"
        label = " - ".join(x for x in (j["singer"], j["song"], j["lang"]) if x) or Path(v).stem
        j["iid"] = self.tree.insert("", "end", values=(label, j["kind"], j["status"], ""))
        self.jobs.append(j)

    def remove_job(self):
        sel = self.tree.selection()
        if not sel:
            return
        j = self.job(sel[0])
        if j and j["status"] == "制作中…":
            messagebox.showinfo("Project Race 单曲", "这首歌正在制作，先按「停止」。")
            return
        self.tree.delete(sel[0])
        self.jobs = [x for x in self.jobs if x["iid"] != sel[0]]

    def job(self, iid):
        return next((x for x in self.jobs if x["iid"] == iid), None)

    def set_status(self, j, status, tag=""):
        j["status"] = status
        vals = list(self.tree.item(j["iid"], "values"))
        vals[2] = status
        vals[3] = f"{j['secs'] / 60:.0f} 分钟" if j["secs"] else ""
        self.tree.item(j["iid"], values=vals, tags=(tag,) if tag else ())

    def open_folder(self):
        sel = self.tree.selection()
        j = self.job(sel[0]) if sel else None
        d = (j and j["out"]) or (j and str(Path(j["video"]).parent))
        if d and Path(d).exists():
            os.startfile(d)

    def open_check(self):
        sel = self.tree.selection()
        j = self.job(sel[0]) if sel else None
        if j and j["check"] and Path(j["check"]).exists():
            os.startfile(j["check"])
        else:
            messagebox.showinfo("Project Race 单曲", "这首歌还没有 check 文件（还没做好，或是用 .kas 重做的）。")

    # ---------------------------------------------------------- TESTING: fix in PolyKara, make again
    def song_files(self):
        """(video, .kas, job) of the song chosen in the list (finished), else of the files in the form."""
        sel = self.tree.selection()
        j = self.job(sel[0]) if sel else None
        if j:
            if j["status"] in ("等待中", "制作中…"):
                messagebox.showinfo("Project Race 单曲", "这首歌还没做好。做好后再修改。")
                return None
            if j["lyr"].lower().endswith(".kas"):
                kas = Path(j["lyr"])
            else:
                out = Path(j["out"]) if j["out"] else Path(j["video"]).parent
                kases = sorted(out.glob("*.kas"), key=lambda p: p.stat().st_mtime, reverse=True) if out.exists() else []
                kas = kases[0] if kases else None
            if not kas or not kas.exists():
                messagebox.showwarning("Project Race 单曲", "找不到这首歌做好的 .kas。")
                return None
            return Path(j["video"]), kas, j
        v, t = self.v_video.get().strip().strip('"'), self.v_lyr.get().strip().strip('"')
        if v and t.lower().endswith(".kas") and Path(v).is_file() and Path(t).is_file():
            return Path(v), Path(t), None
        messagebox.showinfo("Project Race 单曲", "先在列表里点一首做好的歌（或在上面放 MV 和它的 .kas）。")
        return None

    def edit_in_polykara(self):
        got = self.song_files()
        if not got:
            return
        v, kas, _ = got
        if re.search(r" karaoke", v.stem):
            if not messagebox.askyesno("Project Race 单曲", "这个影片已经是做好的卡拉OK视频（上面有字幕）。\n"
                                       "重做要用原本的 MV。还是要打开它来修改吗？"):
                return
        try:
            sid, url, note = polykara_link.open_in_polykara(v, kas)
        except Exception as ex:
            messagebox.showerror("Project Race 单曲", f"打不开 PolyKara：{ex}")
            return
        self.say(f"✏ 在 PolyKara 打开：{kas.name}  ({url})")
        if note:
            self.say("   " + note)
        self.say("   在 PolyKara 拉时间 / 改字，按 Save，然后回来按「🔁 2. 拿回修改，重做视频」。")

    def remake_from_polykara(self):
        got = self.song_files()
        if not got:
            return
        v, kas, j = got
        try:
            kas, changed, bak = polykara_link.take_back(v, kas)
        except Exception as ex:
            messagebox.showinfo("Project Race 单曲", str(ex))
            return
        self.say(f"🔁 拿回 PolyKara 的修改：改了 {changed} 行 → {kas.name}（旧的留在 {bak.name}）")
        if j:
            self.add_job_for(v, kas, j["singer"], j["song"], j["lang"], j["composer"], j["lyricist"])
        else:
            self.add_job_for(v, kas, self.v["singer"].get(), self.v["song"].get(), self.v["lang"].get(),
                             self.v["composer"].get(), self.v["lyricist"].get())
            self.clear_form()
        self.start()

    # ---------------------------------------------------------- making
    def start(self):
        if self.running:
            return
        if self.v_video.get().strip() or self.v_lyr.get().strip():
            if not self.add_job(quiet=False):
                return
        if not any(j["status"] == "等待中" for j in self.jobs):
            messagebox.showinfo("Project Race 单曲", "列表里没有要做的歌。先把 MV 和歌词拖进来。")
            return
        try:
            MAKER_FILE.parent.mkdir(parents=True, exist_ok=True)
            MAKER_FILE.write_text(self.v_maker.get())
        except Exception:
            pass
        self.running = True
        self.btn_start.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self.pb.start(12)
        keep_awake(True)
        threading.Thread(target=self.run_all, daemon=True).start()

    def stop(self):
        if self.proc and self.proc.poll() is None:
            if messagebox.askyesno("Project Race 单曲", "停止正在制作的歌？（这首要重新做）"):
                self.stopped = True
                try:
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.proc.pid)], creationflags=NOWIN,
                                   capture_output=True)
                except Exception:
                    self.proc.kill()

    def run_all(self):
        self.stopped = False
        while not self.stopped:
            j = next((x for x in self.jobs if x["status"] == "等待中"), None)
            if not j:
                break
            self.run_one(j)
        self.msgs.put(("done",))

    def cmd_for(self, j):
        v, t = Path(j["video"]), Path(j["lyr"])
        cmd = [str(PY), "-u", str(HERE / "race.py"), str(v), str(t), "--max-height", "1080"]
        if all((j["singer"], j["song"], j["lang"])):
            cmd += ["--name", f"{j['singer']} - {j['song']} - {j['lang']}"]
        if j["composer"]:
            cmd += ["--composer", j["composer"]]
        if j["lyricist"]:
            cmd += ["--lyricist", j["lyricist"]]
        # 伴奏 / 原唱 audio next to the video are used, as in ProjectRace.bat
        aud = [p for p in v.parent.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXT]
        inst = next((p for p in aud if "伴奏" in p.name), None)
        orig = next((p for p in aud if "原唱" in p.name), None)
        if inst:
            cmd += ["--instrumental-file", str(inst)]
        if orig:
            cmd += ["--original-file", str(orig)]
        if orig and not has_sound(v):
            cmd += ["--audio-file", str(orig)]
        if j["kind"] == "新歌":
            cmd += ["--audio", "tracks", "--maker", j["maker"]]
            if not t.suffix.lower() == ".ass":
                cmd += ["--voice", "auto"]
            if j["cover"]:
                cmd += ["--cover-subs"]
        return cmd

    def run_one(self, j):
        self.msgs.put(("status", j, "制作中…", ""))
        self.msgs.put(("log", f"\n===== {self.tree.item(j['iid'], 'values')[0]} =====\n"))
        for f in ("last_output.txt", "last_warning.txt"):
            try:
                (HERE / "work" / f).unlink()
            except Exception:
                pass
        t0 = time.time()
        out_lines = []
        code = -1
        try:
            env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8", RACE_ASK="0")
            self.proc = subprocess.Popen(self.cmd_for(j), cwd=str(HERE), stdin=subprocess.DEVNULL,
                                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, creationflags=NOWIN)
            buf = b""
            while True:
                ch = self.proc.stdout.read1(4096) if hasattr(self.proc.stdout, "read1") else self.proc.stdout.read(1)
                if not ch:
                    break
                buf += ch
                parts = re.split(rb"[\r\n]", buf)
                buf = parts.pop()
                for p in parts:
                    s = p.decode("utf-8", "replace").rstrip()
                    if s:
                        out_lines.append(s)
                        self.msgs.put(("line", s, time.time() - t0))
            code = self.proc.wait()
        except Exception as ex:
            self.msgs.put(("log", f"✖ {ex}\n"))
        j["secs"] = time.time() - t0
        text = "\n".join(out_lines)
        # where the finished files are
        out = ""
        try:
            lo = HERE / "work" / "last_output.txt"
            if lo.exists():
                out = str(Path(lo.read_text(encoding="utf-8").strip().splitlines()[0]).parent)
        except Exception:
            pass
        if not out:
            name = f"{j['singer']} - {j['song']} - {j['lang']}" if all((j["singer"], j["song"], j["lang"])) else ""
            try:
                cand = race.song_folder(j["video"], name or race.delivery_name(Path(j["video"]), Path(j["lyr"])))
            except Exception:
                cand = Path(j["video"]).parent
            out = str(cand if Path(cand).exists() else Path(j["video"]).parent)
        j["out"] = out
        cf = next((l[len("CHECK FILE:"):].strip() for l in reversed(out_lines) if l.startswith("CHECK FILE:")), "")
        j["check"] = cf if cf and Path(cf).exists() else ""
        warn = []
        if "CREDITS MISSING" in text:
            warn.append("没有作曲／作词")
        try:
            lw = HERE / "work" / "last_warning.txt"
            if lw.exists():
                warn.append(lw.read_text(encoding="utf-8").strip()[:60])
        except Exception:
            pass
        if j["check"]:
            try:
                if any(l.startswith("❌") for l in Path(j["check"]).read_text(encoding="utf-8", errors="ignore").splitlines()):
                    warn.append("歌词可能对不上，请看 check 文件")
            except Exception:
                pass
        if self.stopped:
            self.msgs.put(("status", j, "■ 停止了", "bad"))
        elif code == 0:
            if warn:
                self.msgs.put(("status", j, "⚠ 做好了，请检查：" + "；".join(warn), "warn"))
            else:
                self.msgs.put(("status", j, "✔ 完成", "ok"))
        else:
            last = next((l for l in reversed(out_lines) if l.strip().startswith("✖")), "")
            self.msgs.put(("status", j, "✖ 失败 " + (last.strip()[:60] if last else "（看制作记录）"), "bad"))

    # ---------------------------------------------------------- talking to the window from the work thread
    def say(self, s):
        self.log.configure(state="normal")
        self.log.insert("end", s if s.endswith("\n") else s + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def pump(self):
        try:
            while True:
                m = self.msgs.get_nowait()
                if m[0] == "guess":
                    if m[1] == self.guess_id:
                        self.fill(m[2])
                elif m[0] == "line":
                    s, el = m[1], m[2]
                    self.say(s)
                    if not re.match(r"^\s*\d+%\|", s):          # not the progress-bar lines of the AI
                        self.v_step.set(f"[{el / 60:.0f} 分钟]  {s.strip()[:110]}")
                elif m[0] == "log":
                    self.say(m[1])
                elif m[0] == "status":
                    self.set_status(m[1], m[2], m[3])
                elif m[0] == "done":
                    self.running = False
                    self.pb.stop()
                    keep_awake(False)
                    self.btn_start.configure(state="normal")
                    self.btn_stop.configure(state="disabled")
                    ok = sum(1 for j in self.jobs if j["status"].startswith("✔"))
                    wn = sum(1 for j in self.jobs if j["status"].startswith("⚠"))
                    bd = sum(1 for j in self.jobs if j["status"].startswith(("✖", "■")))
                    self.v_step.set(f"全部做完：✔ {ok}   ⚠ {wn}   ✖ {bd}。双击列表里的歌，打开它的文件夹。")
                    try:
                        self.root.bell()
                    except Exception:
                        pass
        except queue.Empty:
            pass
        self.root.after(150, self.pump)

    def close(self):
        if self.running and not messagebox.askyesno("Project Race 单曲", "还在制作中。真的要关掉吗？（正在做的歌会停止）"):
            return
        if self.proc and self.proc.poll() is None:
            try:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.proc.pid)], creationflags=NOWIN,
                               capture_output=True)
            except Exception:
                pass
        keep_awake(False)
        self.root.destroy()


def has_sound(video):
    ff = ""
    try:
        ff = (HERE / ".ffmpeg_path").read_text().strip()
    except Exception:
        pass
    probe = str(Path(ff).parent / "ffprobe.exe") if ff else "ffprobe"
    try:
        r = subprocess.run([probe, "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                            "-of", "csv=p=0", str(video)], capture_output=True, text=True, creationflags=NOWIN,
                           timeout=30)
        return bool(r.stdout.strip())
    except Exception:
        return True


def keep_awake(on):
    """The PC does not go to sleep while songs are being made."""
    if os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(0x80000001 if on else 0x80000000))
    except Exception:
        pass


if __name__ == "__main__":
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)        # sharp text on high-resolution screens
    except Exception:
        pass
    try:                                                       # taskbar shows our icon, not Python's
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("CLD.ProjectRace.Testing")
    except Exception:
        pass
    root = tk.Tk()
    App(root)
    root.mainloop()
