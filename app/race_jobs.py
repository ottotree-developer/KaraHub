"""
SongHub Studio - the song list of Project Race 单曲, without its window.

Songs wait in a list and are made one after another by race.py (same settings as Project Race 单曲:
1080p, Track 1 vocal / Track 2 instrumental, auto singer, opening card, ...). A finished song is put
into PolyKara straight away, so it can be opened in the subtitle editor. A song fixed in the editor
is made again from its .kas (race.py <video> <kas>).
"""
import json, os, re, subprocess, sys, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RACE = ROOT / "engine" / "maker"
sys.path.insert(0, str(RACE))                  # at index 0 so the maker's app.py wins over the app/ folder
import race                                    # noqa: E402  (names, look-ups)
import app as race_app                         # noqa: E402  (guess_card, find_pair, has_sound, keep_awake)
import polykara_link                           # noqa: E402

PY = RACE / ".venv" / "Scripts" / "python.exe"
NOWIN = 0x08000000 if os.name == "nt" else 0
MAKERS = race_app.MAKERS
MAKER_FILE = RACE / "work" / "last_maker.txt"
AUDIO_EXT = race_app.AUDIO_EXT
JOBS_FILE = RACE / "work" / "studio_jobs.json"
QC_FILE = RACE / "work" / "qc.json"


# ------------------------------------------------------------ QC: the team ticks a song once it has been checked
def qc_all():
    try:
        return json.loads(QC_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def qc_set(sid, ok):
    d = qc_all()
    if ok:
        d[sid] = {"ok": True, "at": time.strftime("%Y-%m-%d %H:%M")}
    else:
        d.pop(sid, None)
    QC_FILE.parent.mkdir(parents=True, exist_ok=True)
    QC_FILE.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return d.get(sid)


class Jobs:
    def __init__(self, on_change=None):
        self.jobs = []
        self.lock = threading.Lock()
        self.proc = None
        self.running = False
        self.stopped = False
        self.log = []                          # (n, text)
        self.step = "还没开始。一首歌大约 10–20 分钟。"
        self.on_change = on_change or (lambda: None)
        self._n = 0
        self._load()

    # ------------------------------------------------------------ saved list (survives closing the app)
    def _load(self):
        try:
            for j in json.loads(JOBS_FILE.read_text(encoding="utf-8")):
                if j.get("status") in ("制作中…",):
                    j["status"] = "■ 停止了（App 关掉了）"
                    j["tag"] = "bad"
                self.jobs.append(j)
            self._n = max([j.get("id", 0) for j in self.jobs] + [0])
        except Exception:
            pass

    def _save(self):
        try:
            JOBS_FILE.parent.mkdir(parents=True, exist_ok=True)
            JOBS_FILE.write_text(json.dumps(self.jobs[-200:], ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass

    def say(self, text):
        with self.lock:
            self.log.append((len(self.log), text))
            if len(self.log) > 5000:
                self.log = self.log[-4000:]

    def snapshot(self, since=0):
        with self.lock:
            lines = [t for n, t in self.log if n >= since]
            n = self.log[-1][0] + 1 if self.log else 0
        return {"jobs": self.jobs, "running": self.running, "step": self.step, "log": lines, "next": n,
                "maker": self.last_maker()}

    @staticmethod
    def last_maker():
        try:
            m = MAKER_FILE.read_text().strip()
            return m if m in ("1", "2", "3") else "1"
        except Exception:
            return "1"

    # ------------------------------------------------------------ list
    def add(self, video, lyr, singer="", song="", lang="", composer="", lyricist="", maker="1", cover=False):
        video, lyr = Path(video), Path(lyr)
        self._n += 1
        j = dict(id=self._n, video=str(video), lyr=str(lyr), singer=singer.strip(), song=song.strip(),
                 lang=lang.strip(), composer=race.credit_names(composer or ""),
                 lyricist=race.credit_names(lyricist or ""), maker=str(maker or "1"),
                 # the MV's own lyrics under ours: "blur" (default) / "keep" / "remove" (cover was a tick box:
                 # True = search harder, still passed on for jobs saved by an older version)
                 cover=cover is True, video_text=cover if cover in ("blur", "keep", "remove") else "blur",
                 status="等待中", tag="", out="", check="", kas="", sid="", secs=0,
                 kind="重做" if lyr.suffix.lower() == ".kas" else "新歌")
        j["label"] = " - ".join(x for x in (j["singer"], j["song"], j["lang"]) if x) or video.stem
        self.jobs.append(j)
        self._save()
        self.on_change()
        return j

    def remove(self, jid):
        j = self.job(jid)
        if j and j["status"] == "制作中…":
            return False
        self.jobs = [x for x in self.jobs if x["id"] != jid]
        self._save()
        return True

    def clear_done(self):
        self.jobs = [x for x in self.jobs if x["status"] in ("等待中", "制作中…")]
        self._save()

    def to_front(self, j):
        """A remade song jumps the queue: it is made right after the song being made now (before the rest of a
        batch). Several remakes keep the order they were asked in."""
        rest = [x for x in self.jobs if x is not j]
        at = next((i for i, x in enumerate(rest) if x["status"] == "等待中" and not x.get("first")), len(rest))
        j["first"] = True
        self.jobs = rest[:at] + [j] + rest[at:]
        self._save()
        self.on_change()

    def job(self, jid):
        return next((x for x in self.jobs if x["id"] == jid), None)

    # ------------------------------------------------------------ making
    def start(self, maker=None):
        if maker in ("1", "2", "3"):
            try:
                MAKER_FILE.parent.mkdir(parents=True, exist_ok=True)
                MAKER_FILE.write_text(maker)
            except Exception:
                pass
        if self.running or not any(j["status"] == "等待中" for j in self.jobs):
            return False
        self.running = True
        threading.Thread(target=self._run_all, daemon=True).start()
        return True

    def stop(self):
        self.stopped = True
        if self.proc and self.proc.poll() is None:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.proc.pid)], creationflags=NOWIN,
                           capture_output=True)

    def _run_all(self):
        self.stopped = False
        race_app.keep_awake(True)
        try:
            while not self.stopped:
                j = next((x for x in self.jobs if x["status"] == "等待中"), None)
                if not j:
                    break
                self._run_one(j)
                self._save()
                self.on_change()
        finally:
            race_app.keep_awake(False)
            self.running = False
            ok = sum(1 for j in self.jobs if j["status"].startswith("✔"))
            wn = sum(1 for j in self.jobs if j["status"].startswith("⚠"))
            bd = sum(1 for j in self.jobs if j["status"].startswith(("✖", "■")))
            self.step = f"全部做完：✔ {ok}   ⚠ {wn}   ✖ {bd}"
            self.on_change()

    def _cmd(self, j):
        v, t = Path(j["video"]), Path(j["lyr"])
        # a remake is made on the song's "(无字幕)" video (race.py uses the MV only when the opening card changed)
        clean = polykara_link.clean_video(t) if j["kind"] == "重做" else None
        extra = []
        if clean and clean.resolve() != v.resolve():
            if v.is_file():
                extra = ["--clean-video", str(clean)]
            else:
                v, extra = clean, ["--from-clean"]        # the MV was moved / deleted
        cmd = [str(PY), "-u", str(RACE / "race.py"), str(v), str(t), "--max-height", "1080", *extra]
        if all((j["singer"], j["song"], j["lang"])):
            cmd += ["--name", f"{j['singer']} - {j['song']} - {j['lang']}"]
        if j["composer"]:
            cmd += ["--composer", j["composer"]]
        if j["lyricist"]:
            cmd += ["--lyricist", j["lyricist"]]
        aud = [p for p in v.parent.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXT]
        inst = next((p for p in aud if "伴奏" in p.name), None)
        orig = next((p for p in aud if "原唱" in p.name), None)
        if inst:
            cmd += ["--instrumental-file", str(inst)]
        if orig:
            cmd += ["--original-file", str(orig)]
        if orig and not race_app.has_sound(v):
            cmd += ["--audio-file", str(orig)]
        if j["kind"] == "重做" and j.get("maker"):
            cmd += ["--maker-default", j["maker"]]         # only when the first run's settings are lost
        if j["kind"] == "新歌":
            cmd += ["--audio", "tracks", "--maker", j["maker"]]
            if t.suffix.lower() != ".ass":
                cmd += ["--voice", "auto"]
            cmd += ["--video-text", j.get("video_text") or "blur"]
            if j.get("cover") is True:
                cmd += ["--cover-subs"]
        return cmd

    def _set(self, j, status, tag=""):
        j["status"], j["tag"] = status, tag
        self.on_change()

    def _run_one(self, j):
        self._set(j, "制作中…")
        self.say(f"\n===== {j['label']} ({j['kind']}) =====")
        for f in ("last_output.txt", "last_warning.txt"):
            try:
                (RACE / "work" / f).unlink()
            except Exception:
                pass
        t0 = time.time()
        out_lines, code = [], -1
        try:
            env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8", RACE_ASK="0")
            self.proc = subprocess.Popen(self._cmd(j), cwd=str(RACE), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, env=env, creationflags=NOWIN)
            buf = b""
            while True:
                ch = self.proc.stdout.read1(4096)
                if not ch:
                    break
                buf += ch
                parts = re.split(rb"[\r\n]", buf)
                buf = parts.pop()
                for p in parts:
                    s = p.decode("utf-8", "replace").rstrip()
                    if not s:
                        continue
                    out_lines.append(s)
                    if not re.match(r"^\s*\d+%\|", s) and not s.startswith("frame="):
                        self.say(s)
                        self.step = f"[{(time.time() - t0) / 60:.0f} 分钟] {j['label']}：{s.strip()[:100]}"
                    elif s.startswith("frame="):
                        m = re.search(r"time=(\S+)", s)
                        self.step = f"[{(time.time() - t0) / 60:.0f} 分钟] {j['label']}：出片中 {m.group(1) if m else ''}"
            code = self.proc.wait()
        except Exception as ex:
            self.say(f"✖ {ex}")
        j["secs"] = round(time.time() - t0)
        text = "\n".join(out_lines)
        out = ""
        try:
            lo = RACE / "work" / "last_output.txt"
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
        j["check"] = cf if cf and Path(cf).exists() else j.get("check", "")
        warn = []
        if "CREDITS MISSING" in text:
            warn.append("没有作曲／作词")
        try:
            lw = RACE / "work" / "last_warning.txt"
            if lw.exists():
                warn.append(lw.read_text(encoding="utf-8").strip()[:60])
        except Exception:
            pass
        if j["check"] and j["kind"] == "新歌":
            try:
                if any(l.startswith("❌") for l in Path(j["check"]).read_text(encoding="utf-8", errors="ignore").splitlines()):
                    warn.append("歌词可能对不上，请看 check 文件")
            except Exception:
                pass
        if self.stopped:
            self._set(j, "■ 停止了", "bad")
            return
        if code != 0:
            last = next((l for l in reversed(out_lines) if l.strip().startswith("✖")), "")
            self._set(j, "✖ 失败 " + (last.strip()[:60] if last else "（看制作记录）"), "bad")
            return
        # the song goes into PolyKara: open it in the editor from the list
        try:
            kas = Path(j["lyr"]) if j["kind"] == "重做" else self._find_kas(Path(out))
            if kas:
                j["kas"] = str(kas)
                # the MV's start was cut off: the editor plays the shorter "(无字幕)" video (same timeline as the
                # .kas); remakes still start from the MV itself, cut again the same way
                media = None
                if any("The song starts at" in l for l in out_lines):
                    clean = sorted(Path(out).glob("* (无字幕).mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
                    media = clean[0] if clean else None
                    j["trim_start"] = next((l.split("starts at")[1].split(":")[0].strip() + ":" +
                                            l.split("starts at")[1].split(":")[1][:2]
                                            for l in out_lines if "The song starts at" in l), "")
                sid, _, _ = polykara_link.open_in_polykara(j["video"], kas, browser=False, media=media)
                j["sid"] = sid
        except Exception as ex:
            self.say(f"  (PolyKara：{ex})")
        # a new video of this song: its QC tick is for the old one, so it goes (to be checked again)
        if j.get("sid") and qc_all().get(j["sid"]):
            qc_set(j["sid"], False)
            self.say("  QC：视频重做了，QC 的勾已经拿掉，请再检查一次")
        if warn:
            self._set(j, "⚠ 做好了，请检查：" + "；".join(warn), "warn")
        else:
            self._set(j, "✔ 完成", "ok")

    @staticmethod
    def _find_kas(out):
        if not out.exists():
            return None
        kases = sorted(out.glob("*.kas"), key=lambda p: p.stat().st_mtime, reverse=True)
        return kases[0] if kases else None

    # ------------------------------------------------------------ fixed in the editor -> made again
    @staticmethod
    def known_credits(video, kas, old=None):
        """作曲 / 作词 a remake of this song will have: its last job's, else the first run's (work/*/remake.json of
        this MV, or of a run with the same Singer - Song)."""
        c, l = (old or {}).get("composer", "") or "", (old or {}).get("lyricist", "") or ""
        if c and l:
            return c, l

        def key(s):
            s = re.sub(r"\s*[（(](pinyin|拼音)[)）]", "", str(s or ""), flags=re.I)
            s = re.sub(r"\s*\(无字幕\)|\s+(karaoke|edited)\b.*$", "", s, flags=re.I)
            parts = [p.strip().upper() for p in re.split(r"\s+[-–]\s+", s) if p.strip()]
            return " - ".join(parts[:2]) if len(parts) >= 2 else ""
        keys = {k for k in (key(Path(kas).stem), key(Path(video).stem)) if k}
        runs = []
        for rj in (RACE / "work").glob("*/remake.json"):
            try:
                r = json.loads(rj.read_text(encoding="utf-8"))
            except Exception:
                continue
            if Path(r.get("video", "x")).name == Path(video).name or key(r.get("name")) in keys:
                runs.append((rj.stat().st_mtime, r))
        for _, r in sorted(runs, key=lambda x: -x[0]):
            c, l = c or r.get("composer", "") or "", l or r.get("lyricist", "") or ""
        return c, l

    def credits_check(self, sid, credits=None):
        """({"need_credits": ...} when 作曲 or 作词 is still missing, else None), (video, kas, last job, 作曲, 作词)."""
        link = polykara_link._links().get(sid)
        if not link:
            raise RuntimeError("这首歌不是 Project Race 做的，找不到它的 MV 和 .kas。")
        video, kas = Path(link["video"]), Path(link["kas"])
        old = next((x for x in reversed(self.jobs) if x.get("sid") == sid), None)
        comp, lyr = self.known_credits(video, kas, old)
        if credits:
            comp = (credits.get("composer") or comp or "").strip()
            lyr = (credits.get("lyricist") or lyr or "").strip()
        need = None if (comp and lyr) else {
            "need_credits": {"song": (old or {}).get("label") or kas.stem, "composer": comp, "lyricist": lyr}}
        return need, (video, kas, old, comp, lyr)

    def remake(self, sid, kas_as_is=False, credits=None):
        """Make the song's video again. kas_as_is: the .kas was just fixed in SAYATOO — use it as it is
        (no editor changes or font brought in over it). credits: {composer, lyricist} the team just typed in.
        Without 作曲 or 作词 nothing is done: {"need_credits": {...}} asks the team for them first."""
        need, (video, kas, old, comp, lyr) = self.credits_check(sid, credits)
        if need:
            return need
        if kas_as_is:
            changed = 1
            self.say(f"🔁 {kas.name}：照 SAYATOO 导出的 .kas 重做")
        elif polykara_link.pending(video, kas):
            kas, changed, bak = polykara_link.take_back(video, kas)
            self.say(f"🔁 {kas.name}：改了 {changed} 行（旧的留在 {bak.name}）")
        else:
            changed = 1 if polykara_link.apply_font(sid) else 0
            self.say(f"🔁 {kas.name}：" + ("换了字体" if changed else "没有新的修改，照现在的 .kas 再做一次"))
        j = self.add(video, kas, *(old and (old["singer"], old["song"], old["lang"]) or ("", "", "")), comp, lyr,
                     maker=old["maker"] if old else self.last_maker())
        j["sid"] = sid
        self.to_front(j)
        self.start()
        return {"changed": changed, "job": j["id"]}
