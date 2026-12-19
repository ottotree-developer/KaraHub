#!/usr/bin/env python3
"""
SongHub Studio - Project Race and PolyKara in one app.

One window (Windows' own WebView2). Inside it:
  制作      Project Race 单曲: drop the MV and lyrics, check the opening card, make the songs one by one
  Songs     every song (PolyKara's list); finished Project Race songs appear here by themselves
  editor    PolyKara's subtitle editor (SAYATOO-style dragging); Make video = Project Race makes it again
  Settings / Help
Behind it: PolyKara's engine (polykara-cli web, hidden) and race.py. Closing the window stops them.
"""
import json, os, re, socket, subprocess, sys, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PK = ROOT / "engine" / "editor"
RACE = ROOT / "engine" / "maker"
PORT = 8777
NOWIN = 0x08000000 if os.name == "nt" else 0
LOG = ROOT / "app" / "studio.log"

sys.path.insert(0, str(Path(__file__).resolve().parent))
GENDER_WORDS = {"male": "男", "female": "女", "group": "男女组合"}


def log(msg):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + msg + "\n")
    except Exception:
        pass


def listening(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def needs_setup():
    """Why app\\install.ps1 has to run before the app can open (None: all in place).

    The editor engine is missing, or engine\\maker\\setup.ps1 changed since it last ran (an update brought new
    Python packages), or the window's library is missing. KARAHUB_NO_SETUP=1 skips this check."""
    if os.name != "nt" or os.environ.get("KARAHUB_NO_SETUP") == "1":
        return None
    if not (PK / "polykara-cli.exe").exists():
        return "the subtitle-editor engine is missing"
    try:
        import hashlib
        want = hashlib.sha256((RACE / "setup.ps1").read_bytes()).hexdigest()
        done = RACE / ".setup_done"
        if not done.exists() or want not in done.read_text(encoding="utf-8-sig").lower():
            return "the Python tools need setting up again"
    except OSError:
        pass
    try:
        import webview  # noqa: F401
    except ImportError:
        return "the window library (pywebview) is missing"
    return None


def run_setup(why):
    """Opens app\\install.ps1 in a window of its own (it opens the app again when it is done) and quits."""
    log(f"setup: {why}")
    env = dict(os.environ, SONGHUB_WAIT_PID=str(os.getpid()))
    subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                      str(ROOT / "app" / "install.ps1")], cwd=str(ROOT), env=env,
                     creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
    sys.exit(0)


def engine_env():
    """The engine's environment: race.py's ffmpeg on its PATH. The engine looks for ffmpeg only in its own bin
    folder and on the PATH; setup.ps1 may have put it elsewhere (winget, in the user's own folder: not on the
    PATH of the web version, which runs as SYSTEM). Without it the editor's sound wave stayed empty. Empty
    waves saved while ffmpeg was missing are removed, so they are made again."""
    env = dict(os.environ)
    try:
        saved = RACE / ".ffmpeg_path"
        ff = Path(saved.read_text(encoding="utf-8-sig").strip()) if saved.exists() else None
        if not (ff and ff.is_file()):
            import shutil
            w = shutil.which("ffmpeg")
            ff = Path(w) if w else None
        if ff and ff.is_file():
            env["PATH"] = str(ff.parent) + os.pathsep + env.get("PATH", "")
            for f in (PK / "work" / "peaks").glob("*.json"):
                try:
                    if f.stat().st_size <= 2:
                        f.unlink()
                except OSError:
                    pass
        else:
            log("ffmpeg not found: the editor's sound wave will be empty")
    except Exception as ex:
        log(f"engine PATH: {ex}")
    return env


def start_polykara():
    """PolyKara's engine for this app, hidden. Returns the process (None when one already listens)."""
    # the link between the two engines points at this app's PolyKara
    (RACE / "polykara_link.json").write_text(json.dumps({"polykara": str(PK), "port": PORT}), encoding="utf-8")
    if listening(PORT):
        return None
    out = open(PK / "web.log", "ab")
    p = subprocess.Popen([str(PK / "polykara-cli.exe"), "web", "--port", str(PORT), "--no-open"], cwd=str(PK),
                         stdin=subprocess.DEVNULL, stdout=out, stderr=out, creationflags=NOWIN, env=engine_env())
    for _ in range(80):
        if listening(PORT):
            return p
        time.sleep(0.25)
    raise RuntimeError("PolyKara did not start (see engine\\editor\\web.log)")


class Api:
    """What the window's pages can ask of Python (window.pywebview.api.*)."""

    def __init__(self):
        import race_jobs
        self._rj = race_jobs
        self._jobs = race_jobs.Jobs()
        self._window = None

    # ---- files
    def pick(self, kind):
        import webview
        if kind == "folder":
            r = self._window.create_file_dialog(webview.FileDialog.FOLDER, allow_multiple=True)
        else:
            # the names may only have letters and spaces (a "/" makes pywebview refuse: the button did nothing)
            types = {"video": ("MV 影片 (*.mp4;*.mov;*.mkv;*.webm;*.m4v;*.avi;*.ts;*.flv)", "全部 (*.*)"),
                     "lyrics": ("歌词 txt kas lrc ass (*.txt;*.kas;*.lrc;*.ass)", "全部 (*.*)")}.get(kind, ("全部 (*.*)",))
            r = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True, file_types=types)
        return list(r or [])

    def take_drop(self, names):
        """Full paths of the files just dropped (the page posted them to the window first), by their names."""
        from urllib.parse import unquote
        from webview.dom import _dnd_state
        out = []
        for name in names:
            hit = next((it for it in _dnd_state["paths"] if unquote(it[0]) == name), None)
            if hit:
                out.append(unquote(hit[1]))
                _dnd_state["paths"].remove(hit)
        if len(out) < len(names):
            log(f"drop: names {names} -> paths {out} (window had {_dnd_state['paths']})")
        _dnd_state["paths"].clear()                     # nothing left over for a later drop
        return out

    def sort_files(self, paths):
        """Dropped / picked paths -> {"pairs": [[video, lyrics], ...], "video": .., "lyrics": .., "problems": [..]}."""
        ra = self._rj.race_app
        out = {"pairs": [], "video": "", "lyrics": "", "problems": []}
        for p in map(Path, paths):
            if p.is_dir():
                v, t = ra.find_pair(p)
                if v and t:
                    out["pairs"].append([str(v), str(t)])
                else:
                    out["problems"].append(f"{p.name}：文件夹里要有 MV 和 歌词 .txt（或 .kas）")
            elif p.suffix.lower() in ra.VIDEO_EXT:
                out["video"] = str(p)
            elif p.suffix.lower() in ra.LYR_EXT:
                out["lyrics"] = str(p)
            elif p.suffix.lower() == ".kax":
                out["problems"].append(f"{p.name}：这是 卡拉字幕精灵 的项目文件（.kax），请在 SAYATOO 里另存成 .kas")
            else:
                out["problems"].append(f"不认识这个文件：{p.name}")
        if len(out["pairs"]) == 1 and not out["video"]:
            out["video"], out["lyrics"] = out["pairs"].pop()
        return out

    def scan_batch(self, folder):
        """Batch: every song folder inside `folder` (and `folder` itself) that has an MV and lyrics.
        Songs already made (a "... karaoke.mp4" in the folder or in its song folder, or a folder with only a
        .kas and no lyrics .txt: a finished song) are left out.
        Returns {"pairs": [[video, lyrics], ...], "done": [names], "missing": [names]}."""
        ra = self._rj.race_app
        root = Path(folder)
        out = {"pairs": [], "done": [], "missing": []}
        if not root.is_dir():
            return out
        cands = [root] + sorted([d for d in root.iterdir() if d.is_dir()], key=lambda p: p.name.lower())
        for d in cands:
            try:
                made = any(d.glob("* karaoke*.mp4")) or any(d.glob("*/* karaoke*.mp4"))
                v, t = ra.find_pair(d)
            except Exception:
                continue
            if v and t and Path(t).suffix.lower() == ".kas":
                made = True                              # only a .kas: a finished song (its video has our lyrics)
            if v and t:
                (out["done"].append(d.name) if made else out["pairs"].append([str(v), str(t)]))
            elif d != root and not made:
                out["missing"].append(d.name)
        return out

    def guess(self, video, lyrics):
        video, lyrics = self._clean_path(video), self._clean_path(lyrics)
        try:
            g = self._rj.race_app.guess_card(video, lyrics)
        except Exception as ex:
            g = ("", "", "", "", "", f"(自动填写失败：{ex})")
        return dict(zip(("singer", "song", "lang", "composer", "lyricist", "note"), g))

    # ---- the list
    @staticmethod
    def _clean_path(p):
        """A path as typed or pasted: Windows "复制文件地址" puts it in quotes ("C:\\...\\x.mp4")."""
        return (p or "").strip().strip('"\'“”‘’').strip()

    def add(self, job):
        ra = self._rj.race_app
        video, lyrics = self._clean_path(job.get("video")), self._clean_path(job.get("lyrics"))
        # put the other way round (lyrics in the MV box, MV in the lyrics box): just swap them
        if Path(video).suffix.lower() in ra.LYR_EXT and Path(lyrics).suffix.lower() in ra.VIDEO_EXT:
            video, lyrics = lyrics, video
        if not video:
            return {"error": "请先放 MV 影片。"}
        if not Path(video).is_file():
            return {"error": f"找不到这个 MV 文件（可能被移走或改了名字）：\n{video}"}
        if Path(video).suffix.lower() not in ra.VIDEO_EXT:
            return {"error": f"MV 那一格放的不是影片：{Path(video).name}"}
        if not lyrics:
            return {"error": "请先放歌词 .txt（或改好的 .kas）。"}
        if not Path(lyrics).is_file():
            return {"error": f"找不到这个歌词文件（可能被移走或改了名字）：\n{lyrics}"}
        if Path(lyrics).suffix.lower() not in ra.LYR_EXT:
            return {"error": f"歌词那一格放的不是歌词（要 .txt / .kas / .lrc / .ass）：{Path(lyrics).name}"}
        if Path(lyrics).suffix.lower() == ".kas" and not (job.get("composer", "").strip() and job.get("lyricist", "").strip()):
            return {"error": "这是重做（放的是 .kas）：请先填好「作曲」和「作词」再加入。"}
        j = self._jobs.add(video, lyrics, job.get("singer", ""), job.get("song", ""), job.get("lang", ""),
                          job.get("composer", ""), job.get("lyricist", ""), job.get("maker", "1"), job.get("cover", False))
        return {"id": j["id"]}

    def add_folders(self, pairs, maker, cover):
        n = 0
        for v, t in pairs:
            g = self.guess(v, t)
            self._jobs.add(v, t, g["singer"], g["song"], g["lang"], g["composer"], g["lyricist"], maker, cover)
            n += 1
        return n

    def state(self, since=0):
        st = self._jobs.snapshot(since)
        # songs opened in SAYATOO: has their .kas been saved there since?
        jobs = []
        for j in st["jobs"]:
            if j.get("sy_mtime"):
                j = dict(j)
                try:
                    j["sy_saved"] = self.sayatoo_saved(j["id"])
                except Exception:
                    j["sy_saved"] = False
            jobs.append(j)
        st["jobs"] = jobs
        return st

    def start(self, maker):
        return self._jobs.start(maker)

    def stop(self):
        self._jobs.stop()
        return True

    def remove(self, jid):
        return self._jobs.remove(jid)

    def clear_done(self):
        self._jobs.clear_done()
        return True

    def remake(self, sid, credits=None):
        try:
            return self._jobs.remake(sid, credits=credits)
        except Exception as ex:
            return {"error": str(ex)}

    # ---- the editor's preview: what Project Race will put in the video
    def song_info(self, sid):
        """{race, font, colours, card: {title, rows: [[label, value], ...]}} for a Project Race song."""
        rj = self._rj
        link = rj.polykara_link._links().get(sid)
        if not link:
            return {"race": False}
        race = rj.race
        job = next((j for j in reversed(self._jobs.jobs) if j.get("sid") == sid), None) or {}
        info = {k: job.get(k, "") for k in ("singer", "song", "lang", "composer", "lyricist", "maker")}
        # what the first run used (remake.json kept with the video's AI work)
        if not all(info.get(k) for k in ("singer", "song", "composer")):
            vname = Path(link["video"]).name
            for f in (RACE / "work").glob("*/remake.json"):
                try:
                    r = json.loads(f.read_text(encoding="utf-8"))
                except Exception:
                    continue
                if Path(r.get("video", "")).name == vname:
                    parts = [p.strip() for p in str(r.get("name", "")).split(" - ")]
                    info["singer"] = info["singer"] or r.get("artist") or (parts[0] if len(parts) >= 3 else "")
                    info["song"] = info["song"] or r.get("title") or (parts[1] if len(parts) >= 3 else "")
                    info["lang"] = info["lang"] or r.get("card_lang") or (parts[-1] if len(parts) >= 3 else "")
                    for k in ("composer", "lyricist", "maker"):
                        info[k] = info[k] or str(r.get(k) or "")
                    break
        if not info["song"]:
            parts = [p.strip() for p in Path(link["kas"]).stem.split(" - ")]
            if len(parts) >= 3:
                info["singer"], info["song"], info["lang"] = info["singer"] or parts[0], parts[1], info["lang"] or parts[-1]
        import datetime, re as _re
        labels, sep = race.card_labels(info["lang"])
        maker = race.MAKERS.get(str(info["maker"] or ""), "") if hasattr(race, "MAKERS") else ""
        rows = [[labels[0], info["singer"]], [labels[1], info["composer"]], [labels[2], info["lyricist"]]]
        if maker:
            rows.append([labels[3], f"CLD_{maker}_{datetime.date.today().strftime('%m%y')}"])
        title = _re.sub(r"\s*[（(](PINYIN|拼音)[)）]", "", info["song"] or "", flags=_re.I).strip().upper()
        cols = {k: "#{:02X}{:02X}{:02X}".format(*v) for k, v in race.KAS_VOICE_RGB.items()}
        try:
            sung = race.kas_colour(link["kas"])[0] or ""
        except Exception:
            sung = ""
        if link.get("media") and "(无字幕)" in Path(link["media"]).name:
            title, rows = "", []                      # that video already shows the opening card: none on top
        return {"race": True, "font": rj.polykara_link.song_font(sid), "colours": cols, "sung": sung,
                "card": {"title": title, "sep": sep, "rows": [r for r in rows if r[1]]}}

    def auto_voices(self, sid, spans):
        """Who sings each line (男 / 女 / 合): the singers looked up online (Wikidata, as Project Race does);
        for a duet, each line by how high it is sung on the song's original-singer track (both high and low
        in one line = 合). spans: [[start_ms, end_ms] or null, ...] of the editor's lines."""
        rj = self._rj
        race = rj.race
        link = rj.polykara_link._links().get(sid)
        if not link:
            return {"error": "这首歌不是 Project Race 做的。"}
        info = self.song_info(sid)
        singers = next((v for k, v in info.get("card", {}).get("rows", []) if k in ("歌星", "Singer", "Penyanyi")), "")
        if not singers:
            singers = Path(link["kas"]).stem.split(" - ")[0]
        found = {x["name"]: x["gender"] or "?" for x in self.singers(sid)}
        how = "，".join(f"{n} = {GENDER_WORDS.get(g, '查不到')}" for n, g in found.items())
        gs = set()
        for g in found.values():
            gs |= {"male", "female"} if g == "group" else ({g} if g in ("male", "female") else set())
        if len(gs) == 1 and "?" in found.values():
            gs = set()                                   # someone not known: listen to the lines
        voices = [None] * len(spans)
        if len(gs) == 1:
            v = gs.pop()
            voices = [v if sp else None for sp in spans]
            return {"voices": voices, "how": how + f"：全部是{'男' if v == 'male' else '女'}"}
        if gs == {"male", "female"}:
            # telling him from her line by line by listening was tried and is not reliable enough (3P / 薛家燕:
            # 10 of 74 lines as the team marked them), so the lines are left to the team
            return {"voices": voices, "how": how + "：男女都有 —— 请自己分：Shift+点选几行，右键「谁唱这些行」"}
        # nobody found online: one voice for the whole song, guessed from how high it is sung (as Project Race)
        wav = self._vocal16k(link)
        hz = None
        if wav:
            try:
                L = [{"start": sp[0] / 1000, "end": sp[1] / 1000} for sp in spans if sp]
                hz = self._median_pitch(wav, L)
            except Exception:
                hz = None
        if not hz:
            return {"voices": voices, "how": how + "：网上查不到，也听不出来 —— 请在上一步选男或女"}
        v = "female" if hz > 300 else "male"
        return {"voices": [v if sp else None for sp in spans],
                "how": how + f"：网上查不到，听声音（{hz:.0f} Hz）猜是{'女' if v == 'female' else '男'}，请检查"}

    @staticmethod
    def _median_pitch(wav, L):
        """race.py's song_median_pitch on a given 16 kHz mono file."""
        import wave
        import numpy as np
        with wave.open(str(wav)) as w:
            sr = w.getframerate()
            x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
        n_, hop, lo_k, hi_k = 1024, 512, int(sr / 1000), int(sr / 70)
        hz = []
        for l in L:
            seg = x[int(l["start"] * sr):int(l["end"] * sr)]
            rms = np.sqrt(np.mean(seg ** 2)) + 1e-9 if len(seg) else 0
            for k in range(0, len(seg) - n_, hop):
                fr = seg[k:k + n_] * np.hanning(n_)
                if np.sqrt(np.mean(fr ** 2)) < rms * 0.7:
                    continue
                ac = np.fft.irfft(np.abs(np.fft.rfft(fr, 2 * n_)) ** 2)[:n_]
                ac /= ac[0] + 1e-9
                j = lo_k + int(np.argmax(ac[lo_k:hi_k]))
                if ac[j] > 0.5:
                    hz.append(sr / j)
        return float(np.median(hz)) if len(hz) >= 20 else None

    def singers(self, sid):
        """The song's singers and what is known of them: [{name, gender}] (gender: male / female / group /
        None). Looked up online once (Wikidata, as Project Race does); a correction by the team wins."""
        rj = self._rj
        race = rj.race
        link = rj.polykara_link._links().get(sid) or {}
        info = self.song_info(sid)
        singers = next((v for k, v in info.get("card", {}).get("rows", []) if k in ("歌星", "Singer", "Penyanyi")), "")
        if not singers and link:
            singers = Path(link["kas"]).stem.split(" - ")[0]
        import re as _re
        names = [n.strip() for part in race.singer_names(singers) for n in _re.split(r"[，、,;；/&＆×]+", part)
                 if len(n.strip()) > 1]
        out = []
        for n in names[:6]:
            try:
                g = race.singer_gender(n)
            except Exception:
                g = None
            out.append({"name": n, "gender": g})
        return out

    def set_singer_gender(self, name, gender):
        """The team's own answer for a singer (kept in engine\\maker\\work\\song_facts.json: the maker uses it too)."""
        g = gender if gender in ("male", "female", "group") else None
        self._rj.race._save_fact("gender:" + name.lower(), g)
        return True

    def _vocal16k(self, link):
        """The song's original-singer track as 16 kHz mono (made once), or None."""
        import re as _re
        kas = Path(link["kas"])
        vocal = kas.with_name(_re.sub(r"\s*\((auto|edited)\)$", "", kas.stem) + " - 1.mp3")
        if not vocal.exists():
            return None
        out = RACE / "work" / "_voices" / (kas.stem[:60] + ".wav")
        if out.exists() and out.stat().st_mtime >= vocal.stat().st_mtime:
            return out
        out.parent.mkdir(parents=True, exist_ok=True)
        try:
            ff = (RACE / ".ffmpeg_path").read_text(encoding="utf-8-sig").strip() or "ffmpeg"
        except Exception:
            ff = "ffmpeg"
        r = subprocess.run([ff, "-y", "-v", "error", "-i", str(vocal), "-ac", "1", "-ar", "16000", str(out)],
                           capture_output=True, creationflags=NOWIN)
        return out if r.returncode == 0 and out.exists() else None

    def fonts(self):
        """The fonts installed on this computer (names as Windows lists them)."""
        import winreg
        names = set()
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                k = winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts")
            except OSError:
                continue
            i = 0
            while True:
                try:
                    n = winreg.EnumValue(k, i)[0]
                except OSError:
                    break
                i += 1
                for part in n.split(" & "):
                    part = part.split(" (")[0].strip()
                    part = part.replace(" Bold Italic", "").replace(" Bold", "").replace(" Italic", "").replace(" Regular", "")
                    if part:
                        names.add(part)
        return sorted(names, key=lambda s: (not any("一" <= c <= "鿿" for c in s), s.lower()))

    def set_font(self, sid, family):
        try:
            self._rj.polykara_link.set_song_font(sid, family)
            return {"ok": True}
        except Exception as ex:
            return {"error": str(ex)}

    def word_time(self, sid, lyr_path):
        """Lyrics with only line times (an LRC) -> every word timed by Project Race on this song's MV (the LRC's
        line times guide it, the singing checks them). Returns {"kas": path} of the timing-only result, or
        {"error": ...}. The song's own files are not touched (the result goes to race\\work\\_wordtime)."""
        link = self._rj.polykara_link._links().get(sid)
        if not link:
            return {"error": "这首歌不是 Project Race 做的，找不到它的 MV。"}
        p = Path(lyr_path)
        if not p.is_absolute():
            p = PK / p
        if not p.exists():
            return {"error": f"找不到歌词文件：{p}"}
        out = RACE / "work" / "_wordtime" / sid
        if out.exists():
            for f in out.glob("*"):
                try:
                    f.unlink()
                except Exception:
                    pass
        out.mkdir(parents=True, exist_ok=True)
        name = re.sub(r"\s*\((auto|edited)\)$", "", Path(link["kas"]).stem)
        py = RACE / ".venv" / "Scripts" / "python.exe"
        env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8", RACE_ASK="0")
        cmd = [str(py), "-u", str(RACE / "race.py"), link["video"], str(p), "--no-render", "--no-proofread",
               "--max-height", "1080", "--out", str(out), "--name", name, "--voice", "auto"]
        try:
            r = subprocess.run(cmd, cwd=str(RACE), capture_output=True, env=env, creationflags=NOWIN, timeout=3600)
        except subprocess.TimeoutExpired:
            return {"error": "对时间超过 1 小时，停止了。"}
        kas = sorted(out.glob("*.kas"))
        text = r.stdout.decode("utf-8", "replace")
        if r.returncode != 0 or not kas:
            last = [l for l in text.splitlines() if l.strip()][-3:]
            return {"error": "Project Race 对时间失败：" + " / ".join(last)}
        notes = [l.strip() for l in text.splitlines() if l.strip().startswith(("⚠ LRC", "❌ THIS LRC", "  LRC times", "LRC times"))]
        return {"kas": str(kas[0]), "notes": notes[:12]}

    # ---- 卡拉字幕精灵 (SAYATOO) as the editor
    SAYATOO = Path(r"C:\Program Files\Sayatoo Software\SubtitleMaker2")

    def _sayatoo_exe(self):
        """SayaStartup.exe of the newest SAYATOO version installed (how Windows opens its .kax files)."""
        if not self.SAYATOO.exists():
            return None
        for d in sorted((p for p in self.SAYATOO.iterdir() if p.is_dir()), reverse=True):
            for name in ("SayaStartup.exe", "SayaSub2.exe"):
                if (d / name).exists():
                    return d / name
        return None

    def _job_kas(self, j):
        """The song's newest .kas in its folder (the one SAYATOO saves), or None."""
        if j.get("kas") and Path(j["kas"]).exists():
            folder = Path(j["kas"]).parent
        elif j.get("out") and Path(j["out"]).exists():
            folder = Path(j["out"])
        else:
            return None
        kases = [p for p in folder.glob("*.kas")]
        return max(kases, key=lambda p: p.stat().st_mtime) if kases else None

    def sayatoo_running(self):
        """Is SAYATOO open (and with which song)? Its title gets a * as soon as a .kas is opened (it is taken in
        as a new project), so "unsaved" does not mean anything was changed."""
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "Get-Process SayaSub2 -ErrorAction SilentlyContinue | ForEach-Object { $_.MainWindowTitle }"],
                           capture_output=True, text=True, creationflags=NOWIN)
        titles = [t.strip() for t in r.stdout.splitlines() if t.strip()]
        return {"open": bool(titles), "unsaved": any(t.endswith("*") for t in titles), "titles": titles}

    SAYATOO_CODECS = ("h264", "mpeg4", "mpeg2video", "mpeg1video", "wmv1", "wmv2", "wmv3", "vc1", "msmpeg4v3", "mjpeg")

    def _video_codec(self, path):
        try:
            ff = (RACE / ".ffmpeg_path").read_text(encoding="utf-8-sig").strip() or "ffmpeg"
        except Exception:
            ff = "ffmpeg"
        fp = str(Path(ff).with_name("ffprobe" + Path(ff).suffix)) if ff != "ffmpeg" else "ffprobe"
        r = subprocess.run([fp, "-v", "quiet", "-select_streams", "v:0", "-show_entries",
                            "stream=codec_name:format=duration", "-of", "json", str(path)],
                           capture_output=True, text=True, creationflags=NOWIN)
        try:
            d = json.loads(r.stdout)
            return (d["streams"][0]["codec_name"] if d.get("streams") else ""), float(d["format"]["duration"])
        except Exception:
            return "", 0.0

    def _sayatoo_media(self, kas, j=None):
        """The video to drag into SAYATOO (it opens a .kas as lyrics only; the video is always put in by hand).
        The song's (无字幕) video first: same timeline as the .kas (also when the MV's start was cut off) and
        H.264. Else the video written in the .kas, else the job's MV. Returns (video, problem: "" / "missing" /
        the codec name when SAYATOO may not play it). Nothing is written."""
        clean = sorted(kas.parent.glob("*(无字幕).mp4"), key=lambda p: (kas.stem.split(" - ")[0] not in p.stem, p.name))
        if clean:
            return str(clean[0]), ""
        media = ""
        try:
            d = json.loads(kas.read_text(encoding="utf-8-sig"))
            media = d["project_setting"]["media_script"]["playlists"][0]["producers"][0]["filename"] or ""
        except Exception:
            pass
        if not (media and Path(media).exists()) and j and j.get("video") and Path(j["video"]).exists():
            media = j["video"]
        if not media or not Path(media).exists():
            return media, "missing"
        codec, _ = self._video_codec(media)
        return media, ("" if not codec or codec in self.SAYATOO_CODECS else codec)

    @staticmethod
    def _copy_text(text):
        """Puts text on the clipboard (passed through an environment variable: no quoting problems)."""
        env = dict(os.environ, PR_CLIP=text)
        subprocess.run(["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value $env:PR_CLIP"],
                       env=env, creationflags=NOWIN, capture_output=True)

    def open_sayatoo(self, jid):
        """制作 list: opens the song's .kas in SAYATOO."""
        j = self._jobs.job(jid)
        if not j:
            return {"error": "列表里找不到这首歌。"}
        return self._open_sayatoo(j, self._jobs._save)

    # ---- the same from the Songs page (a song not in the 制作 list any more): by the song's id
    SY_SONGS = RACE / "work" / "sayatoo_songs.json"

    def _sy_songs(self):
        try:
            return json.loads(self.SY_SONGS.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _song_rec(self, sid):
        """{kas, out, video, sy_kas, sy_mtime} for a Project Race song on the Songs page, or None."""
        link = self._rj.polykara_link._links().get(sid)
        if not link or not link.get("kas"):
            return None
        rec = dict(self._sy_songs().get(sid, {}))
        rec.update(kas=link["kas"], out=str(Path(link["kas"]).parent), video=link.get("video", ""), sid=sid)
        return rec

    def _save_song_rec(self, rec):
        d = self._sy_songs()
        d[rec["sid"]] = {k: rec[k] for k in ("sy_kas", "sy_mtime") if k in rec}
        self.SY_SONGS.parent.mkdir(parents=True, exist_ok=True)
        self.SY_SONGS.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")

    def open_sayatoo_song(self, sid):
        rec = self._song_rec(sid)
        if not rec:
            return {"error": "这首歌不是 Project Race 做的，找不到它的 .kas。"}
        return self._open_sayatoo(rec, lambda: self._save_song_rec(rec))

    def sayatoo_song_saved(self, sid):
        return bool(self._sayatoo_export(self._song_rec(sid)))

    def remake_sayatoo_song(self, sid, credits=None):
        rec = self._song_rec(sid)
        if not rec:
            return {"error": "这首歌不是 Project Race 做的，找不到它的 .kas。"}
        try:                                               # 作曲 / 作词 first, before the export is taken in
            need, _ = self._jobs.credits_check(sid, credits)
        except Exception as ex:
            return {"error": str(ex)}
        if need:
            return need
        kas, err = self._take_sayatoo_export(rec)
        if err:
            return {"error": err}
        try:
            r = self._jobs.remake(sid, kas_as_is=True, credits=credits)
        except Exception as ex:
            return {"error": str(ex)}
        if r.get("need_credits"):
            return r
        rec.pop("sy_mtime", None)                          # this export is used: the button goes away
        self._save_song_rec(rec)
        return {"job": r["job"], "kas": kas.name}

    def _open_sayatoo(self, j, save):
        """Opens the song's .kas in SAYATOO and copies the video's path (SAYATOO takes in only the lyrics).
        Remembers when, so an export made in SAYATOO afterwards can be told apart."""
        kas = self._job_kas(j)
        if not kas:
            return {"error": "找不到这首歌的 .kas。"}
        exe = self._sayatoo_exe()
        try:
            media, problem = self._sayatoo_media(kas, j)
        except Exception:
            media, problem = "", ""
        if media and problem != "missing":
            self._copy_text(media)                       # to paste in SAYATOO's open-video window
        # when it was opened: only a .kas exported after this counts (not an older one on the Desktop)
        j["sy_kas"], j["sy_mtime"] = str(kas), max(time.time(), kas.stat().st_mtime)
        save()
        if not exe:
            subprocess.Popen(["explorer", "/select,", str(kas)])
            return {"error": "这台电脑没有装 卡拉字幕精灵（SAYATOO）。已经打开 .kas 的文件夹。"}
        # SAYATOO asks for administrator rights: Popen (CreateProcess) fails with WinError 740,
        # ShellExecute starts it the way a double-click does
        import ctypes
        r = ctypes.windll.shell32.ShellExecuteW(None, "open", str(exe), f'"{kas}"', str(exe.parent), 1)
        if r <= 32:
            return {"error": f"SAYATOO 打不开（{r}）。"}
        # SAYATOO opens the .kas minimized (and runs as administrator, so only a restore request gets
        # through): ask its window to come up once it is there
        threading.Thread(target=self._restore_sayatoo, args=(kas.stem,), daemon=True).start()
        return {"ok": True, "kas": str(kas), "video": media,
                "missing_video": media if problem == "missing" else "",
                "bad_codec": problem if problem not in ("", "missing") else ""}

    @staticmethod
    def _restore_sayatoo(stem, wait=25.0):
        import ctypes
        from ctypes import wintypes as W
        u = ctypes.windll.user32
        end = time.time() + wait
        while time.time() < end:
            found = []

            def cb(h, _):
                n = u.GetWindowTextLengthW(h)
                if n:
                    b = ctypes.create_unicode_buffer(n + 1)
                    u.GetWindowTextW(h, b, n + 1)
                    if b.value.startswith(stem) and "SayaSub" in b.value:
                        found.append(h)
                return True
            u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, W.HWND, W.LPARAM)(cb), 0)
            if found:
                time.sleep(1.0)
                for h in found:
                    if u.IsIconic(h):
                        u.PostMessageW(h, 0x0112, 0xF120, 0)          # WM_SYSCOMMAND / SC_RESTORE
                return
            time.sleep(0.5)

    def show_kas(self, jid):
        """The song's folder with its .kas selected (to drag it into SAYATOO by hand)."""
        j = self._jobs.job(jid)
        kas = self._job_kas(j) if j else None
        if kas:
            subprocess.Popen(["explorer", "/select,", str(kas)])
            return True
        return False

    @staticmethod
    def _export_dirs():
        home = Path.home()
        dirs = [home / "Desktop", home / "OneDrive" / "Desktop", home / "Documents", home / "Downloads"]
        return [d for d in dirs if d.is_dir()]

    def _sayatoo_export(self, j, ext=".kas"):
        """The .kas exported from SAYATOO since the song was opened there: in the song's folder, or — SAYATOO
        exports to the last folder it used, often the Desktop — a file of the same name in Desktop /
        Documents / Downloads. None if there is none yet."""
        if not j or not j.get("sy_mtime"):
            return None
        kas = Path(j.get("sy_kas") or j.get("kas") or "")
        found = []
        if ext == ".kas":
            k = self._job_kas(j)
            if k:
                found.append(k)
        for d in self._export_dirs():
            p = d / (kas.stem + ext)
            if p.exists():
                found.append(p)
        if ext != ".kas" and kas.parent.is_dir():
            found += list(kas.parent.glob("*" + ext))
        new = [p for p in found if p.stat().st_mtime > j["sy_mtime"] + 1]
        return max(new, key=lambda p: p.stat().st_mtime) if new else None

    def sayatoo_saved(self, jid):
        """Has a .kas been exported from SAYATOO since the song was opened there?"""
        return bool(self._sayatoo_export(self._jobs.job(jid)))

    def _take_sayatoo_export(self, j):
        """(the song's .kas, now holding the SAYATOO export, error text or "")."""
        kas = self._job_kas(j)
        if not kas:
            return None, "找不到这首歌的 .kas。"
        if not j.get("sy_mtime"):
            return None, "请先按「用 SAYATOO 修改」打开这首歌，改好导出 .kas 后再按。"
        new = self._sayatoo_export(j)
        if not new:
            kax = self._sayatoo_export(j, ".kax")
            return None, (("SAYATOO 存成了 .kax（SAYATOO 自己的格式，这里读不了）：\n" + str(kax) + "\n\n" if kax else
                           "还没有从 SAYATOO 导出 .kas。\n\n") +
                          "在 SAYATOO 用 文件 → 导出 → KAS，存到歌的文件夹（或桌面），名字不要改，再按一次。")
        if new.parent != kas.parent or new.name != kas.name:
            # exported somewhere else (the Desktop): the song folder's .kas is kept as .bak, the export
            # takes its place, so the folder holds the fixed .kas
            import shutil
            shutil.copy2(kas, kas.with_name(kas.name + time.strftime(".bak-%Y%m%d-%H%M%S")))
            shutil.copy2(new, kas)
        return kas, ""

    def remake_sayatoo(self, jid, credits=None):
        """Make the video again from the .kas saved in SAYATOO (same card, logo, colours and audio).
        Without 作曲 or 作词 nothing is done: {"need_credits": {...}} asks the team for them first."""
        j = self._jobs.job(jid)
        if not j:
            return {"error": "列表里找不到这首歌。"}
        comp, lyr = self._jobs.known_credits(j["video"], self._job_kas(j) or j.get("lyrics", ""), j)
        if credits:
            comp = (credits.get("composer") or comp or "").strip()
            lyr = (credits.get("lyricist") or lyr or "").strip()
        if not (comp and lyr):
            return {"need_credits": {"song": j.get("label") or Path(j["video"]).stem, "composer": comp, "lyricist": lyr}}
        kas, err = self._take_sayatoo_export(j)
        if err:
            return {"error": err}
        n = self._jobs.add(j["video"], kas, j.get("singer", ""), j.get("song", ""), j.get("lang", ""),
                           comp, lyr, j.get("maker", "1"))
        n["sid"] = j.get("sid", "")
        self._jobs.to_front(n)
        self._jobs.start()
        return {"job": n["id"], "kas": kas.name}

    # ---- QC on the Songs page
    def qc_all(self):
        return self._rj.qc_all()

    def qc_set(self, sid, ok):
        return self._rj.qc_set(sid, bool(ok))

    def is_race_song(self, sid):
        return sid in self._rj.polykara_link._links()

    def open_path(self, path):
        if path and Path(path).exists():
            os.startfile(path)
            return True
        return False

    def busy(self):
        return self._jobs.running


def main():
    import webview
    LOG.parent.mkdir(parents=True, exist_ok=True)
    log("start")
    api = Api()
    # songs whose MV start was cut off: the editor plays the "(无字幕)" video (on the .kas's timeline), not the
    # MV — done before the editor starts, so it reads the new list
    try:
        (RACE / "polykara_link.json").write_text(json.dumps({"polykara": str(PK), "port": PORT}), encoding="utf-8")
        n = api._rj.polykara_link.fix_media()
        if n:
            log(f"editor now plays the (无字幕) video of {n} songs")
    except Exception as ex:
        log(f"media: {ex}")
    try:
        pk = start_polykara()
    except Exception as ex:
        log(f"polykara: {ex}")
        raise
    # every Project Race song has its sound for the editor's waveform (songs linked before this was added)
    try:
        pl = api._rj.polykara_link
        for sid, link in pl._links().items():
            pl.make_wave_audio(PK, sid, link["video"], link["kas"])
    except Exception as ex:
        log(f"wave: {ex}")
    win = webview.create_window("SongHub Studio", f"http://127.0.0.1:{PORT}/#race", js_api=api,
                                width=1440, height=920, min_size=(1000, 680), text_select=True)
    api._window = win

    def closing():
        if api._jobs.running:
            return win.create_confirmation_dialog("SongHub Studio", "还在制作中。真的要关掉吗？（正在做的歌会停止）")
        return True

    def loaded():
        try:
            from webview.dom import DOMEventHandler
            # Dropped files: the page sends the files to the window (it then knows their full paths) and asks
            # take_drop() for them by name (race.js). No drag event goes to Python: pywebview packs the whole
            # event up for that, ~2-3 s for each one, and dragover fires many times a second while a file is
            # held over the window — the window froze and dropped files showed very late.
            # This listener on a hidden element only switches pywebview's file-path catching on.
            win.dom.get_element("#dnd-sink").events.drop += DOMEventHandler(lambda e: None)
        except Exception as ex:
            log(f"drop: {ex}")

    win.events.closing += closing
    win.events.loaded += loaded
    icon = ROOT / "app" / "branding" / "songhub.ico"
    webview.start(private_mode=False, storage_path=str(ROOT / "app" / "webview-data"),
                  icon=str(icon) if icon.exists() else None)
    # the window is closed: stop what runs behind it
    api._jobs.stop()
    if pk and pk.poll() is None:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pk.pid)], creationflags=NOWIN, capture_output=True)
    log("closed")


if __name__ == "__main__":
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("CLD.SongHub.Studio")
    except Exception:
        pass
    # a newer SongHub Studio on GitHub: take it, then open the new version (not when a window is already open)
    if not listening(PORT):
        try:
            import update
            news = update.update(ROOT, log)
        except Exception as ex:
            news = None
            log(f"update: {ex}")
        if news:
            try:
                import ctypes
                ctypes.windll.user32.MessageBoxW(None, f"SongHub Studio 已自动更新到最新版本。\n\n{news}", "SongHub Studio", 0x40)
            except Exception:
                pass
            subprocess.Popen([sys.executable, str(Path(__file__).resolve())], cwd=str(ROOT))
            sys.exit(0)
        # an update brought new Python packages, or a part is missing: the installer puts it right and reopens the app
        why = needs_setup()
        if why:
            run_setup(why)
        # the Desktop icon follows the app's name and logo (after an update too); quiet, and quick when it is right
        try:
            subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                              str(ROOT / "app" / "make_shortcut.ps1")], cwd=str(ROOT),
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception as ex:
            log(f"shortcut: {ex}")
    main()
