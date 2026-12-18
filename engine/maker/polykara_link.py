#!/usr/bin/env python3
"""
Project Race <-> PolyKara (testing).

Project Race makes the song; PolyKara's subtitle editor is where you fix it:
  1. open_in_polykara(video, kas)  - the song opens in PolyKara's editor (the MV and Project Race's .kas)
  2. fix the timing / words there (drag like SAYATOO) and press Save
  3. take_back(video, kas)         - PolyKara's timing is written into Project Race's own .kas
                                     (the look - font, colour, rows, singers - stays exactly as it was;
                                     the old .kas is kept as "<name>.kas.bak-<time>")
  then Project Race makes the video again from that .kas (race.py <video> <kas>), as usual.

Which PolyKara: polykara_link.json next to this file {"polykara": "...", "port": 8766}, else
C:\\Users\\<you>\\Desktop\\PolyKara-Testing.
"""
import copy, csv, hashlib, io, json, os, re, shutil, socket, subprocess, sys, time, webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
CFG_FILE = HERE / "polykara_link.json"
LINKS = HERE / "work" / "polykara_links.json"
NOWIN = 0x08000000 if os.name == "nt" else 0
SONGS_HEAD = ("id,url,title,artist,lyricist,composer,producer,template,language,subtitle_langs,lyrics_file,"
              "word_timing_file,logo_file,prompt_ms,align_model,lyric_sources,lyric_pages,voice,blur_lyrics,"
              "instrumental_file,colors,lyrics_mode,text_remove,recognizer")

# Project Race language names -> PolyKara language codes
LANG = {"英语": "en", "华语": "zh", "中文": "zh", "国语": "zh", "粤语": "yue", "福建": "nan", "闽南语": "nan",
        "马来语": "ms", "印尼语": "id", "日语": "ja", "韩语": "ko", "泰语": "th", "越南语": "vi",
        "淡米尔语": "ta", "泰米尔语": "ta", "印度语": "hi", "菲律宾语": "tl", "西班牙语": "es", "法语": "fr", "德语": "de",
        "english": "en", "malay": "ms", "indonesian": "id", "japanese": "ja", "korean": "ko", "thai": "th",
        "chinese": "zh", "mandarin": "zh", "cantonese": "yue", "hokkien": "nan", "tamil": "ta"}


def config():
    cfg = {"polykara": str(Path.home() / "Desktop" / "PolyKara-Testing"), "port": 8766}
    try:
        cfg.update(json.loads(CFG_FILE.read_text(encoding="utf-8")))
    except Exception:
        pass
    return Path(cfg["polykara"]), int(cfg["port"])


def song_id(kas):
    """A PolyKara song id for this song folder: readable, and different for each folder."""
    kas = Path(kas)
    base = re.sub(r"\s*\((auto|edited)\)$", "", kas.stem, flags=re.I)
    slug = re.sub(r"[^a-z0-9]+", "-", base.lower()).strip("-")[:36] or "song"
    h = hashlib.sha1(str(kas.parent.resolve()).lower().encode("utf-8")).hexdigest()[:6]
    return f"pr-{slug}-{h}"


def _links():
    try:
        return json.loads(LINKS.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_links(d):
    LINKS.parent.mkdir(parents=True, exist_ok=True)
    LINKS.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


# ------------------------------------------------------------------ PolyKara's songs.csv and web server
def _add_song(pk, sid, video, kas):
    """The song's row in PolyKara's songs.csv (the video the editor plays), added once; a row already there
    gets the new video when it changed (a start cut off: the editor then plays the shorter video)."""
    path = pk / "songs.csv"
    if not path.exists() and (pk / "polykara-cli.exe").exists():
        # a fresh install has no song list yet: the editor's own columns
        path.write_text(SONGS_HEAD + "\n", encoding="utf-8")
    text = path.read_text(encoding="utf-8-sig") if path.exists() else ""
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        raise RuntimeError(f"PolyKara songs.csv not found or empty: {path}")
    head = rows[0]
    if any(r and r[0] == sid for r in rows[1:]):
        ui = head.index("url") if "url" in head else 1
        want = str(Path(video).resolve())
        changed = False
        for r in rows[1:]:
            if r and r[0] == sid and len(r) > ui and r[ui] != want:
                r[ui], changed = want, True
        if changed:
            out = io.StringIO()
            csv.writer(out, lineterminator="\n").writerows(rows)
            path.write_text(out.getvalue(), encoding="utf-8")
        return
    parts = [p.strip() for p in re.split(r"\s+[-–]\s+", re.sub(r"\s*\((auto|edited)\)$", "", Path(kas).stem))]
    singer, song, lang = (parts + ["", "", ""])[:3] if len(parts) >= 3 else ("", Path(kas).stem, "")
    code = LANG.get(lang.strip().lower(), LANG.get(lang.strip(), ""))
    vals = {"id": sid, "url": str(Path(video).resolve()), "title": song, "artist": singer, "template": "solo",
            "language": code, "prompt_ms": "1000", "align_model": "auto"}
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow([vals.get(c, "") for c in head])
    with open(path, "a", encoding="utf-8", newline="") as f:
        if text and not text.endswith("\n"):
            f.write("\n")
        f.write(out.getvalue())


def _listening(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def ensure_server(pk, port):
    if _listening(port):
        return
    exe = pk / "polykara-cli.exe"
    if not exe.exists():
        raise RuntimeError(f"PolyKara not found: {exe}")
    log = open(pk / "web-link.log", "ab")
    subprocess.Popen([str(exe), "web", "--port", str(port), "--no-open"], cwd=str(pk), stdin=subprocess.DEVNULL,
                     stdout=log, stderr=log, creationflags=NOWIN | 0x00000008)     # DETACHED_PROCESS
    for _ in range(40):
        if _listening(port):
            return
        time.sleep(0.25)
    raise RuntimeError(f"PolyKara did not start (see {pk / 'web-link.log'})")


# ------------------------------------------------------------------ 1. open
def clean_video(kas):
    """Project Race's "... (无字幕).mp4" next to the .kas, or None. It is the video the .kas was timed on: when
    the MV's start was cut off (SYSTEM OF A DOWN - SUGAR: 47 s) the MV itself is that much off."""
    kas = Path(kas)
    base = re.sub(r"\s*\((auto|edited)\)$", "", kas.stem, flags=re.I)
    for p in [kas.parent / f"{base} (无字幕).mp4"] + sorted(kas.parent.glob("* (无字幕).mp4")):
        if p.is_file():
            return p
    return None


def fix_media():
    """Songs given to the editor before it played the "(无字幕)" video: it played the MV, so where the MV's start
    was cut off every word looked early / late. They now play the "(无字幕)" video. Returns how many changed."""
    try:
        pk, _ = config()
        links = _links()
    except Exception:
        return 0
    n = 0
    for sid, l in links.items():
        try:
            if l.get("media") and Path(l["media"]).exists():
                continue
            media = clean_video(l.get("kas", ""))
            if not media:
                continue
            _add_song(pk, sid, media, l["kas"])
            l["media"] = str(media.resolve())
            make_wave_audio(pk, sid, media, l["kas"])
            n += 1
        except Exception:
            continue
    if n:
        _save_links(links)
    return n


def open_in_polykara(video, kas, browser=True, media=None):
    """Opens the song in PolyKara's subtitle editor. Returns (song id, url, note).
    media: the video the editor plays when it is not the MV itself — Project Race's "(无字幕)" video when the
    MV's start was cut off, so the editor's timeline is the .kas's. `video` stays the MV (for remakes)."""
    pk, port = config()
    video, kas = Path(video), Path(kas)
    media = Path(media) if media else None
    sid = song_id(kas)
    lyr = pk / "work" / "lyrics"
    lyr.mkdir(parents=True, exist_ok=True)
    dst = lyr / f"{sid}.timed.kas"
    links = _links()
    old = links.get(sid, {})
    note = ""
    # edits saved in PolyKara but not taken back yet are kept (never thrown away by opening again)
    if dst.exists() and old.get("given") and dst.stat().st_mtime > old["given"] + 1 and \
            dst.stat().st_mtime > kas.stat().st_mtime:
        note = "PolyKara 里还有上次改好、还没拿回来的 timing，继续用它。"
    else:
        shutil.copyfile(kas, dst)
    if media is None and old.get("media") and Path(old["media"]).exists() and old.get("video") == str(video.resolve()):
        media = Path(old["media"])                     # opened again: still the shorter video
    if media is None:
        media = clean_video(kas)                       # the "(无字幕)" video: always on the .kas's timeline
    _add_song(pk, sid, media or video, kas)
    links[sid] = {**old, "video": str(video.resolve()), "kas": str(kas.resolve()), "given": dst.stat().st_mtime,
                  "media": str(media.resolve()) if media else ""}
    _save_links(links)
    make_wave_audio(pk, sid, media or video, kas)
    ensure_server(pk, port)
    url = f"http://127.0.0.1:{port}/#song={sid}"
    if browser:
        webbrowser.open(url)
    return sid, url, note


def make_wave_audio(pk, sid, video, kas, wait=False):
    """The editor's Sound row (waveform) and its Auto timing listen to work/audio/<id>.flac: made from the
    song's original-singer track ("<name> - 1.mp3", clearest for timing), else from the MV's sound."""
    kas = Path(kas)
    out = pk / "work" / "audio" / f"{sid}.flac"
    vocal = kas.with_name(re.sub(r"\s*\((auto|edited)\)$", "", kas.stem) + " - 1.mp3")
    src = vocal if vocal.exists() else Path(video)
    if out.exists() and out.stat().st_mtime >= src.stat().st_mtime:
        return out

    def work():
        try:
            ff = (HERE / ".ffmpeg_path").read_text(encoding="utf-8-sig").strip() or "ffmpeg"
        except Exception:
            ff = "ffmpeg"
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".part.flac")
        r = subprocess.run([ff, "-y", "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "22050", "-c:a", "flac",
                            str(tmp)], capture_output=True, creationflags=NOWIN)
        if r.returncode == 0 and tmp.exists():
            os.replace(tmp, out)
    if wait:
        work()
    else:
        import threading
        threading.Thread(target=work, daemon=True).start()
    return out


# ------------------------------------------------------------------ singers (男 / 女 / 合), as the team's .kas
# Team files (and Project Race's template): actors 0 "合 ：", 1 "女 ：", 2 "男 ：" are shown in front of the row
# where that singer starts; hidden actors "G" (green) and "R" (red) keep 合 / 女's colour on the rows after it;
# a row with actor -1 is in the lyrics' own colour (blue: 男).
VOICE_NAMES = {"合": "duet", "女": "female", "男": "male", "G": "duet", "R": "female", "B": "male",
               "duet": "duet", "female": "female", "male": "male"}


def _voice_name(name):
    n = re.sub(r"[\s:：]+$", "", str(name or "")).strip()
    return VOICE_NAMES.get(n) or VOICE_NAMES.get(n.lower()) or (n or None)


def _row_voices(block):
    """The singer of each row of a .kas block (None = the song's own voice): rows without their own singer
    carry on with the singer before, as the editor shows them."""
    names = {a.get("id"): a.get("name") for a in block.get("actors", []) or []}
    out, cur = [], None
    for r in block.get("rows", []):
        a = r.get("actor")
        if a is not None and a != -1 and a in names:
            cur = _voice_name(names[a])
        elif a == -1 and cur not in (None, "male"):
            cur = "male" if any(_voice_name(n) == "male" for n in names.values()) else cur
        out.append(cur)
    return out


def _template_actors():
    try:
        t = json.loads((HERE / "templates" / "kas_template_pinyin.kas").read_text(encoding="utf-8-sig"))
        return copy.deepcopy(t["lyrics"][0].get("actors") or [])
    except Exception:
        return []


def _set_singers(block, voices):
    """Writes the singers chosen in the editor into a Project Race .kas block, the team's way."""
    actors = block.get("actors") or []
    if not any(_voice_name(a.get("name")) in ("duet", "female", "male") for a in actors):
        actors = _template_actors()
        if not actors:
            return
        block["actors"] = actors
    by = {}
    for a in actors:
        v = _voice_name(a.get("name"))
        vis = (a.get("style") or {}).get("actor.visible", True)
        by.setdefault((v, bool(vis)), a.get("id"))
    prev = object()
    for r, v in zip(block.get("rows", []), voices):
        if v is None:
            r["actor"] = -1
        elif v != prev:
            aid = by.get((v, True))
            r["actor"] = aid if aid is not None else -1
        else:                                            # the same singer goes on: colour without the label
            aid = by.get((v, False))
            r["actor"] = aid if aid is not None else (-1 if v == "male" else by.get((v, True), -1))
        prev = v


def _set_font(d, family):
    for blk in d.get("lyrics", []):
        blk.setdefault("style", {})["font.family"] = family
        for a in blk.get("actors", []) or []:
            if "font.family" in (a.get("style") or {}):
                a["style"]["font.family"] = family


# ------------------------------------------------------------------ 2. take back
def _rows(d):
    return [r for blk in d.get("lyrics", []) for r in blk.get("rows", [])]


def _words(row):
    return [str(e.get("words", "")).strip() for e in row.get("lyric", {}).get("element", []) if "words" in e]


def merge_kas(orig, edited):
    """Project Race's .kas (dict) with the rows' words and times of PolyKara's .kas (dict).
    Everything else - fonts, colours, places, singers, the media - stays Project Race's.
    Returns (new dict, changed rows)."""
    out = copy.deepcopy(orig)
    o_rows, e_rows = _rows(out), _rows(edited)
    changed = 0
    for i, er in enumerate(e_rows):
        if i < len(o_rows):
            orow = o_rows[i]
        else:                                   # a row added in PolyKara: like the last row of Project Race's
            orow = copy.deepcopy(o_rows[-1] if o_rows else {"flag": 0})
            out["lyrics"][-1].setdefault("rows", []).append(orow)
        before = json.dumps([orow.get("start_time"), orow.get("lyric")], sort_keys=True)
        oel = orow.get("lyric", {}).get("element", [])
        eel = er.get("lyric", {}).get("element", [])
        if _words(orow) == _words(er):
            # same words: only the times change (Project Race's pinyin / romaji stay as they were)
            ew = [e for e in eel if "words" in e]
            k = 0
            for e in oel:
                if "words" not in e:
                    continue
                src = ew[k]
                k += 1
                for key in ("duration", "offset_time"):
                    if key in src:
                        e[key] = src[key]
                    else:
                        e.pop(key, None)
        else:
            orow.setdefault("lyric", {})["element"] = copy.deepcopy(eel)
        if "start_time" in er:
            orow["start_time"] = er["start_time"]
        else:
            orow.pop("start_time", None)
        if json.dumps([orow.get("start_time"), orow.get("lyric")], sort_keys=True) != before:
            changed += 1
    # rows deleted in PolyKara
    extra = len(o_rows) - len(e_rows)
    if extra > 0:
        drop = {id(r) for r in o_rows[len(e_rows):]}
        for blk in out.get("lyrics", []):
            blk["rows"] = [r for r in blk.get("rows", []) if id(r) not in drop]
        changed += extra
    # the singers (男 / 女 / 合): only when the editor changed who sings, written the team's way; otherwise
    # Project Race's own singer marks stay exactly as they were
    if out.get("lyrics") and edited.get("lyrics"):
        blk, eblk = out["lyrics"][0], edited["lyrics"][0]
        want = _row_voices(eblk)
        if len(out["lyrics"]) == 1 and len(want) == len(blk.get("rows", [])) and _row_voices(blk) != want:
            had = _row_voices(blk)
            _set_singers(blk, want)
            changed += sum(1 for a, b in zip(had, want) if a != b)
    return out, changed


def pending(video, kas):
    """True when PolyKara has a Save of this song that was not taken back yet."""
    pk, _ = config()
    sid = song_id(kas)
    src = pk / "work" / "lyrics" / f"{sid}.timed.kas"
    given = _links().get(sid, {}).get("given", 0)
    return src.exists() and src.stat().st_mtime > given + 1


def take_back(video, kas):
    """PolyKara's saved timing -> Project Race's .kas. Returns (kas path, changed rows, backup path).
    Raises RuntimeError when there is nothing new saved in PolyKara."""
    pk, _ = config()
    kas = Path(kas)
    sid = song_id(kas)
    src = pk / "work" / "lyrics" / f"{sid}.timed.kas"
    if not src.exists():
        raise RuntimeError("这首歌还没有在 PolyKara 打开过。先按「在 PolyKara 修改」。")
    links = _links()
    given = links.get(sid, {}).get("given", 0)
    if src.stat().st_mtime <= given + 1:
        raise RuntimeError("PolyKara 里还没有按 Save（或改好的已经拿回来了）。改好后在 PolyKara 按 Save，再按这里。")
    orig = json.loads(kas.read_text(encoding="utf-8-sig"))
    edited = json.loads(src.read_text(encoding="utf-8-sig"))
    if not _rows(edited):
        raise RuntimeError("PolyKara 存的 .kas 里没有歌词。")
    new, changed = merge_kas(orig, edited)
    font = links.get(sid, {}).get("font")
    if font and font != kas_font(orig):
        _set_font(new, font)
        changed += 1
    # fixed by a person now, as after a Save in SAYATOO: a later new run never writes over it
    new.pop("project_race", None)
    bak = kas.with_name(f"{kas.name}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
    shutil.copyfile(kas, bak)
    # written like race.py and the hand-made files: BOM, tab indents, "key" : value, \u escapes
    kas.write_text("﻿" + json.dumps(new, indent="\t", separators=(",", " : "), sort_keys=True, ensure_ascii=True),
                   encoding="utf-8")
    links.setdefault(sid, {}).update(given=src.stat().st_mtime, taken=time.time())
    _save_links(links)
    return kas, changed, bak


def kas_font(d):
    try:
        return d["lyrics"][0]["style"].get("font.family", "")
    except Exception:
        return ""


def song_font(sid):
    """The font chosen for this song in the editor, else the one in its .kas."""
    link = _links().get(sid, {})
    if link.get("font"):
        return link["font"]
    try:
        return kas_font(json.loads(Path(link["kas"]).read_text(encoding="utf-8-sig")))
    except Exception:
        return ""


def set_song_font(sid, family):
    links = _links()
    if sid not in links:
        raise RuntimeError("这首歌不是 Project Race 做的。")
    links[sid]["font"] = family
    _save_links(links)


def apply_font(sid):
    """Writes the chosen font into the song's .kas when nothing else changed (Make video without a Save).
    Returns True when the .kas changed."""
    link = _links().get(sid, {})
    font, kas = link.get("font"), Path(link.get("kas", ""))
    if not font or not kas.is_file():
        return False
    d = json.loads(kas.read_text(encoding="utf-8-sig"))
    if kas_font(d) == font:
        return False
    shutil.copyfile(kas, kas.with_name(f"{kas.name}.bak-{time.strftime('%Y%m%d-%H%M%S')}"))
    _set_font(d, font)
    d.pop("project_race", None)
    kas.write_text("﻿" + json.dumps(d, indent="\t", separators=(",", " : "), sort_keys=True, ensure_ascii=True),
                   encoding="utf-8")
    return True


if __name__ == "__main__":
    # polykara_link.py open <video> <kas>   |   polykara_link.py back <video> <kas>
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 4 or sys.argv[1] not in ("open", "back"):
        sys.exit(__doc__)
    if sys.argv[1] == "open":
        print(open_in_polykara(sys.argv[2], sys.argv[3]))
    else:
        print(take_back(sys.argv[2], sys.argv[3]))
