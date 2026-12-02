#!/usr/bin/env python3
"""
Project Race Studio - Project Race and PolyKara in one app.

One window (Windows' own WebView2). Inside it:
  制作      Project Race 单曲: drop the MV and lyrics, check the opening card, make the songs one by one
  Songs     every song (PolyKara's list); finished Project Race songs appear here by themselves
  editor    PolyKara's subtitle editor (SAYATOO-style dragging); Make video = Project Race makes it again
  Settings / Help
Behind it: PolyKara's engine (polykara-cli web, hidden) and race.py. Closing the window stops them.
"""
import json, os, socket, subprocess, sys, threading, time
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


def start_polykara():
    """PolyKara's engine for this app, hidden. Returns the process (None when one already listens)."""
    # the link between the two engines points at this app's PolyKara
    (RACE / "polykara_link.json").write_text(json.dumps({"polykara": str(PK), "port": PORT}), encoding="utf-8")
    if listening(PORT):
        return None
    out = open(PK / "web.log", "ab")
    p = subprocess.Popen([str(PK / "polykara-cli.exe"), "web", "--port", str(PORT), "--no-open"], cwd=str(PK),
                         stdin=subprocess.DEVNULL, stdout=out, stderr=out, creationflags=NOWIN)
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
            types = {"video": ("MV 影片 (*.mp4;*.mov;*.mkv;*.webm;*.m4v;*.avi;*.ts;*.flv)", "全部 (*.*)"),
                     "lyrics": ("歌词 / KAS (*.txt;*.kas;*.lrc;*.ass)", "全部 (*.*)")}.get(kind, ("全部 (*.*)",))
            r = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True, file_types=types)
        return list(r or [])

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
        try:
            g = self._rj.race_app.guess_card(video, lyrics)
        except Exception as ex:
            g = ("", "", "", "", "", f"(自动填写失败：{ex})")
        return dict(zip(("singer", "song", "lang", "composer", "lyricist", "note"), g))

    # ---- the list
    def add(self, job):
        if not (job.get("video") and Path(job["video"]).is_file()):
            return {"error": "请先放 MV 影片。"}
        if not (job.get("lyrics") and Path(job["lyrics"]).is_file()):
            return {"error": "请先放歌词 .txt（或改好的 .kas）。"}
        j = self._jobs.add(job["video"], job["lyrics"], job.get("singer", ""), job.get("song", ""), job.get("lang", ""),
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
        return self._jobs.snapshot(since)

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

    def remake(self, sid):
        try:
            return self._jobs.remake(sid)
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
    try:
        pk = start_polykara()
    except Exception as ex:
        log(f"polykara: {ex}")
        raise
    api = Api()
    # every Project Race song has its sound for the editor's waveform (songs linked before this was added)
    try:
        pl = api._rj.polykara_link
        for sid, link in pl._links().items():
            pl.make_wave_audio(PK, sid, link["video"], link["kas"])
    except Exception as ex:
        log(f"wave: {ex}")
    win = webview.create_window("Project Race Studio", f"http://127.0.0.1:{PORT}/#race", js_api=api,
                                width=1440, height=920, min_size=(1000, 680), text_select=True)
    api._window = win

    def closing():
        if api._jobs.running:
            return win.create_confirmation_dialog("Project Race Studio", "还在制作中。真的要关掉吗？（正在做的歌会停止）")
        return True

    def on_drop(event):
        files = [f.get("pywebviewFullPath") for f in (event.get("dataTransfer", {}) or {}).get("files", [])]
        files = [f for f in files if f]
        if files:
            win.evaluate_js(f"window.RaceTab && window.RaceTab.dropped({json.dumps(files)})")

    def loaded():
        try:
            from webview.dom import DOMEventHandler
            win.dom.document.events.dragenter += DOMEventHandler(lambda e: None, True, True)
            win.dom.document.events.dragover += DOMEventHandler(lambda e: None, True, True)
            win.dom.document.events.drop += DOMEventHandler(on_drop, True, True)
        except Exception as ex:
            log(f"drop: {ex}")

    win.events.closing += closing
    win.events.loaded += loaded
    icon = ROOT / "app" / "branding" / "project_race.ico"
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
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("CLD.ProjectRace.Studio")
    except Exception:
        pass
    main()
