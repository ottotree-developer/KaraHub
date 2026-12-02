#!/usr/bin/env python3
"""
PROJECT RACE — Race mode.  Version 3.3 (Nov 2026)

Runs around the clock. Staff drop one folder per song into  Inbox/ :
    <Artist> - <Title> - <Language>/
        the music video (.mp4 / .mov / .mkv …)
        the lyrics (.txt, UTF-8)
        optional: … 伴奏.mp3 (official instrumental), … 原唱.mp3 (original singer)
Add #blur to a folder name to blur the video's own lyrics, #keep to keep the lyric rows as written.

Each song is made in 1080p with KTV left/right audio, then moved to  Done/ :
    1 Ready            lyrics check passed — spot-check, publish, then move to 5 Published
    2 Needs review     ⚠ watch the flagged times; fix the .txt and drag the folder back into Inbox
    3 Lyrics mismatch  ❌ the lyrics don't match this version; fix the .txt and drag back into Inbox
    4 Failed           something went wrong; see "process log.txt" in the folder
    5 Published        staff move songs here after publishing
Done/Checklist.html lists every song with links; Done/Checklist.csv opens in Excel or Numbers.
Cloud upload: fill in cloud_settings.json (Amazon S3 / Alibaba Cloud OSS) and every Ready song is
uploaded to the shared outlet library; songs moved out of Ready are taken down again.
"""
import csv, hashlib, html, json, os, re, shutil, subprocess, sys, threading, time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
INBOX, DONE = HERE / "Inbox", HERE / "Done"
RACE = Path(os.environ.get("RACE_SCRIPT", HERE / "race.py"))
DB = DONE / ".checklist.json"
SETTINGS = HERE / "race_settings.json"
STATUS_DIRS = {"ready": "1 Ready", "review": "2 Needs review", "mismatch": "3 Lyrics mismatch",
               "failed": "4 Failed", "published": "5 Published"}
LABEL = {"ready": "Ready", "review": "Needs review", "mismatch": "Lyrics mismatch",
         "failed": "Failed", "published": "Published"}
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi", ".mpg", ".mpeg"}
AUDIO_EXT = {".mp3", ".m4a", ".wav", ".aac", ".flac"}
SETTLE = int(os.environ.get("RACE_SETTLE", 120))     # seconds a folder must sit unchanged (still copying?)
INCOMPLETE_AFTER = 30 * 60                           # incomplete folders go to Failed after 30 minutes
TIMEOUT = 90 * 60                                    # one song may take at most 90 minutes
MIN_FREE_GB = 15
LOCK = threading.RLock()                             # the checklist is shared with the cloud uploader

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def log(msg):
    print(f"[{datetime.now():%d %b %H:%M}] {msg}", flush=True)


def settings():
    s = {"target": 20000, "start_count": 40000, "max_height": 1080, "audio": "tracks"}
    try:
        s.update(json.loads(SETTINGS.read_text(encoding="utf-8")))
    except Exception:
        SETTINGS.write_text(json.dumps(s, indent=1), encoding="utf-8")
    return s


def keep_awake():
    """Stop the computer sleeping while Race mode runs."""
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["caffeinate", "-ims", "-w", str(os.getpid())])
        elif os.name == "nt":
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)   # continuous + system
    except Exception:
        pass


def free_gb(p):
    try:
        return shutil.disk_usage(p).free / 1e9
    except Exception:
        return 999


# ---------------------------------------------------------------- song folders
def files_in(folder):
    return [f for f in folder.rglob("*") if f.is_file() and not f.name.startswith(".")]


def last_change(folder):
    times = [folder.stat().st_mtime] + [f.stat().st_mtime for f in files_in(folder)]
    return max(times)


def pick(folder):
    """The video, lyrics, 伴奏 and 原唱 files in a song folder."""
    fs = [f for f in folder.iterdir() if f.is_file() and not f.name.startswith(".")]
    vids = [f for f in fs if f.suffix.lower() in VIDEO_EXT and " karaoke" not in f.stem]
    lyrs = [f for f in fs if f.suffix.lower() in (".txt", ".lrc") and " karaoke" not in f.name
            and f.name != "process log.txt"]
    # "<name> - 1.mp3" / "- 2.mp3" are KTV delivery files Project Race made last time: not inputs
    auds = [f for f in fs if f.suffix.lower() in AUDIO_EXT and not re.search(r" - [12]$", f.stem)]
    inst_w = ("伴奏", "instrumental", "minus one", "minusone", "minus-one", "backing track", "off vocal",
              "off-vocal", "offvocal", "karaoke")
    inst = next((f for f in auds if any(w in f.stem.lower() for w in inst_w)), None)
    orig = next((f for f in auds if f is not inst and not any(w in f.stem.lower() for w in inst_w)
                 and any(w in f.stem.lower() for w in ("原唱", "vocal", "original"))), None)
    other = [f for f in auds if f not in (inst, orig)]
    vid = max(vids, key=lambda f: f.stat().st_size) if vids else None
    return vid, (lyrs[0] if lyrs else None), inst, orig, (other[0] if other else None)


def parse_name(name):
    tags = set(t.lower() for t in re.findall(r"#(\w+)", name))
    clean = re.sub(r"\s*#\w+", "", name).strip()
    parts = [p.strip() for p in re.split(r"\s+-\s+", clean) if p.strip()]
    if len(parts) >= 2:
        return parts[0], parts[1], (parts[2] if len(parts) > 2 else ""), tags, clean
    return "", clean, "", tags, clean


def work_dir_for(video):
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", video.stem)[:40]
    h = hashlib.sha1(f"{video.name}|{video.stat().st_size}".encode()).hexdigest()[:8]
    return HERE / "work" / f"{stem}_{h}"


# ---------------------------------------------------------------- checklist store
def load_db():
    try:
        return json.loads(DB.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_db(db):
    tmp = DB.with_suffix(".tmp")
    tmp.write_text(json.dumps(db, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, DB)


def unique_dest(parent, name):
    d = parent / name
    n = 2
    while d.exists():
        d = parent / f"{name} ({n})"
        n += 1
    return d


def sync_with_folders(db):
    """Staff move folders between Done/ subfolders (e.g. into 5 Published); follow them."""
    where = {}
    for key, sub in STATUS_DIRS.items():
        d = DONE / sub
        if d.exists():
            for f in d.iterdir():
                if f.is_dir():
                    where[f.name] = (key, f)
    inbox = {f.name for f in INBOX.iterdir() if f.is_dir()} if INBOX.exists() else set()
    for name, rec in db.items():
        if name in where:
            key, path = where[name]
            rec["status"] = key
            rec["folder"] = str(path.relative_to(DONE))
            vids = sorted(path.glob("* karaoke.mp4"))
            rec["video"] = str(vids[0].relative_to(DONE)) if vids else ""
        elif name in inbox:
            rec["status"] = "queued"
        else:
            rec["status"] = "missing"
    return db


# ---------------------------------------------------------------- processing
def process(folder, cfg):
    artist, title, lang, tags, clean = parse_name(folder.name)
    vid, lyr, inst, orig, other = pick(folder)
    started = time.time()
    rec = {"song": clean, "artist": artist, "title": title, "language": lang,
           "started": datetime.now().isoformat(timespec="seconds")}
    if not vid or not lyr:
        rec.update(status="failed", note="Missing " + ("the video" if not vid else "the lyrics .txt") + " in the folder")
        return rec, "failed"

    args = [sys.executable, str(RACE), str(vid), str(lyr), "--audio", cfg.get("audio", "tracks"),
            "--max-height", str(cfg.get("max_height", 1080))]
    if title:
        args += ["--title", title]
    if artist:
        args += ["--artist", artist]
    if inst:
        args += ["--instrumental-file", str(inst)]
    if orig:
        args += ["--original-file", str(orig)]
    if "blur" in tags:
        args += ["--cover-subs"]
    if "keep" in tags:
        args += ["--keep-lines"]
    if "pinyin" in tags:
        args += ["--pinyin"]
    if "keepall" in tags:                                        # keep lines with faint background singing
        args += ["--keep-faint"]
    # .kas lyric colour (handbook): #female = red, #duet = green, otherwise male = blue
    args += ["--voice", "female" if "female" in tags else "duet" if "duet" in tags else "male"]
    args += ["--name", clean]                                    # Singer - Song - Language
    # opening card "Subtitling : CLD_<name>_<MMYY>": #qing / #jin / #tian in the folder name, else the
    # "maker" in race_settings.json (1 = Xiao Qing, 2 = Xiao Jin, 3 = Xiao Tian)
    maker = "1" if "qing" in tags else "2" if "jin" in tags else "3" if "tian" in tags else str(cfg.get("maker", ""))
    if maker:
        args += ["--maker", maker]
    # a video without sound needs its audio from a separate file
    try:
        sys.path.insert(0, str(HERE))
        import race as _race                                     # noqa: E402  (helpers only)
        if not _race.has_audio(vid):
            extra = orig or other
            if extra:
                args += ["--audio-file", str(extra)]
    except Exception:
        pass

    logf = folder / "process log.txt"
    with open(logf, "w", encoding="utf-8") as lf:
        lf.write(f"Race mode {datetime.now():%Y-%m-%d %H:%M}\n" + " ".join(args) + "\n\n")
        lf.flush()
        try:
            env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
            rc = subprocess.run(args, cwd=str(HERE), stdout=lf, stderr=subprocess.STDOUT,
                                timeout=TIMEOUT, env=env).returncode
        except subprocess.TimeoutExpired:
            rc = "timeout"
    rec["minutes"] = round((time.time() - started) / 60, 1)

    outs = sorted(folder.glob("* karaoke.mp4")) + sorted(folder.glob("* karaoke 拼音.mp4"))
    chk = sorted(folder.glob("* karaoke check.txt")) + sorted(folder.glob("* karaoke 拼音 check.txt"))
    if rc != 0 or not outs:
        lines = [l.strip() for l in logf.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
        err = next((l for l in reversed(lines) if l.startswith("✖")), lines[-1] if lines else "No output")
        rec.update(note=("Took more than 90 minutes" if rc == "timeout" else err)[:300])
        return rec, "failed"
    text = chk[0].read_text(encoding="utf-8") if chk else ""
    lines = [l.strip() for l in text.splitlines()[1:] if l.strip()]
    if "❌" in text:
        key = "mismatch"
    elif "⚠" in text:
        key = "review"
    else:
        key = "ready"
    rec["note"] = next((l for l in lines if l[:1] in "❌⚠"), lines[0] if lines else "")[:300]
    # free the large temporary files of songs that passed (keep the small timing file)
    if key == "ready":
        try:
            wd = work_dir_for(vid)
            for f in list(wd.glob("*.wav")) + list(wd.glob("emission.*")) + [wd / "htdemucs"]:
                shutil.rmtree(f) if f.is_dir() else f.unlink()
        except Exception:
            pass
    return rec, key


# ---------------------------------------------------------------- checklist page
def write_checklist(db, cfg):
    rows = sorted(db.values(), key=lambda r: r.get("done", ""), reverse=True)
    counts = {k: sum(1 for r in rows if r.get("status") == k) for k in list(STATUS_DIRS) + ["queued"]}
    finished = counts["ready"] + counts["published"]
    target = int(cfg.get("target", 20000))
    start = int(cfg.get("start_count", 40000))
    pct = min(100, finished / max(1, target) * 100)
    today = datetime.now().strftime("%Y-%m-%d")
    done_today = sum(1 for r in rows if r.get("done", "").startswith(today))
    waiting = len([f for f in INBOX.iterdir() if f.is_dir()]) if INBOX.exists() else 0

    # CSV for Excel / Numbers
    with open(DONE / "Checklist.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Song", "Artist", "Title", "Language", "Status", "Finished", "Minutes", "Check note", "Cloud", "Video file", "Folder"])
        for r in rows:
            w.writerow([r.get("song"), r.get("artist"), r.get("title"), r.get("language"),
                        LABEL.get(r.get("status"), r.get("status", "").title()), r.get("done", "").replace("T", " "),
                        r.get("minutes", ""), r.get("note", ""),
                        ("Uploaded " + r.get("cloud_at", "").replace("T", " ")) if r.get("cloud") == "uploaded" else (r.get("cloud") or ""),
                        str(DONE / r["video"]) if r.get("video") else "", str(DONE / r["folder"]) if r.get("folder") else ""])

    def cloud_cell(r):
        c = r.get("cloud")
        if c == "uploaded":
            return '<span class="ok">✓ ' + html.escape((r.get("cloud_at") or "")[11:16]) + '</span>'
        if c == "retry":
            return '<span class="warn" title="' + html.escape(r.get("cloud_error", "")) + '">Retrying</span>'
        if c == "removed":
            return "Taken down"
        return "Waiting" if r.get("status") in ("ready", "published") else "–"

    def link(rel, text):
        if not rel:
            return ""
        return f'<a href="{html.escape(quote(rel.replace(os.sep, "/")))}">{text}</a>'

    trs = []
    for i, r in enumerate(rows, 1):
        st = r.get("status", "")
        trs.append(
            f'<tr data-s="{st}"><td class="n">{len(rows) - i + 1}</td>'
            f'<td><b>{html.escape(r.get("title") or r.get("song", ""))}</b><span>{html.escape(r.get("artist", ""))}'
            f'{(" · " + html.escape(r["language"])) if r.get("language") else ""}</span></td>'
            f'<td><i class="pill {st}">{LABEL.get(st, st.title())}</i></td>'
            f'<td class="n">{html.escape(r.get("done", "").replace("T", " ")[:16])}</td>'
            f'<td class="note">{html.escape(r.get("note", ""))}</td>'
            f'<td class="n">{cloud_cell(r)}</td>'
            f'<td class="lk">{link(r.get("video"), "▶ Play")} {link(r.get("folder"), "Folder")}</td></tr>')

    chips = "".join(f'<button data-f="{k}">{LABEL[k]} <b>{counts[k]}</b></button>' for k in STATUS_DIRS)
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="refresh" content="60">
<title>Project Race checklist</title><style>
:root{{--bg:#F3F4F9;--card:#fff;--ink:#191A33;--mut:#5A5D7A;--line:#D9DCE8;--amber:#FFC247;--acc:#A86A00;
--ok:#1E7F57;--warn:#9A6100;--bad:#B4233A;--pub:#3456C9}}
@media (prefers-color-scheme:dark){{:root{{--bg:#111228;--card:#1A1C3A;--ink:#ECEBFA;--mut:#A3A5C4;--line:#2E3160;
--acc:#FFC247;--ok:#4FD1A0;--warn:#FFC247;--bad:#FF6B7D;--pub:#8FA8FF}}}}
*{{box-sizing:border-box}} body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 -apple-system,"Segoe UI",system-ui,sans-serif;padding:24px 16px 48px}}
.w{{max-width:1100px;margin:0 auto;display:flex;flex-direction:column;gap:16px}}
h1{{margin:0;font-size:28px}} .tag{{color:var(--acc);font-weight:700}} .mut{{color:var(--mut);font-size:13px}}
.bar{{height:14px;border-radius:7px;background:var(--line);overflow:hidden}} .bar i{{display:block;height:100%;width:{pct:.2f}%;background:var(--amber)}}
.kp{{display:flex;flex-wrap:wrap;gap:24px}} .kp div b{{display:block;font-size:24px;font-variant-numeric:tabular-nums}} .kp span{{color:var(--mut);font-size:13px}}
.f{{display:flex;flex-wrap:wrap;gap:8px}} .f button,.f input{{font:inherit;border:1px solid var(--line);background:var(--card);color:var(--ink);border-radius:8px;padding:6px 12px;cursor:pointer}}
.f button[aria-pressed=true]{{border-color:var(--acc);box-shadow:0 0 0 1px var(--acc)}} .f input{{flex:1 1 220px;cursor:text}}
.t{{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:12px}}
table{{border-collapse:collapse;width:100%}} th,td{{text-align:left;padding:9px 12px;border-top:1px solid var(--line);vertical-align:top}}
th{{border-top:0;color:var(--mut);font-size:12px;font-weight:600}} td span{{display:block;color:var(--mut);font-size:13px}}
td.n{{font-variant-numeric:tabular-nums;white-space:nowrap;color:var(--mut)}} td.note{{color:var(--mut);font-size:13px;max-width:360px}}
td .ok{{color:var(--ok);font-weight:600}} td .warn{{color:var(--warn);font-weight:600}}
td.lk a{{color:var(--acc);font-weight:600;margin-right:10px;white-space:nowrap}}
.pill{{font-style:normal;font-size:12px;font-weight:600;border:1px solid currentColor;border-radius:99px;padding:1px 9px;white-space:nowrap}}
.ready{{color:var(--ok)}} .review,.queued{{color:var(--warn)}} .mismatch,.failed,.missing{{color:var(--bad)}} .published{{color:var(--pub)}}
</style></head><body><div class="w">
<div><h1>Project Race checklist</h1><div class="tag">An up-to-date song database is the key success factor.</div>
<div class="mut">Updated {datetime.now():%d %b %Y, %H:%M} · refreshes every minute</div></div>
<div class="kp"><div><b>{finished:,} / {target:,}</b><span>songs ready or published</span></div>
<div><b>{start + finished:,}</b><span>library size if all are published</span></div>
<div><b>{sum(1 for r in rows if r.get("cloud") == "uploaded"):,}</b><span>in the cloud library</span></div>
<div><b>{done_today}</b><span>finished today</span></div><div><b>{waiting}</b><span>waiting in Inbox</span></div></div>
<div class="bar" role="img" aria-label="{pct:.1f}% of target"><i></i></div>
<div class="f"><button data-f="" aria-pressed="true">All <b>{len(rows)}</b></button>{chips}<input id="q" placeholder="Search song or artist"></div>
<div class="t"><table><thead><tr><th>#</th><th>Song</th><th>Status</th><th>Finished</th><th>Lyrics check</th><th>Cloud</th><th>Links</th></tr></thead>
<tbody>{''.join(trs) or '<tr><td colspan="7">No songs yet. Drop song folders into the Inbox folder.</td></tr>'}</tbody></table></div>
<div class="mut">Ready: spot-check, publish, then move the folder into “5 Published”. Needs review / Lyrics mismatch: fix the lyrics .txt and drag the folder back into Inbox.</div>
</div><script>
var f='',q=document.getElementById('q');
function ap(){{var t=q.value.toLowerCase();document.querySelectorAll('tbody tr[data-s]').forEach(function(r){{
r.hidden=(f&&r.dataset.s!==f)||(t&&r.textContent.toLowerCase().indexOf(t)<0)}})}}
document.querySelectorAll('.f button').forEach(function(b){{b.onclick=function(){{f=b.dataset.f;
document.querySelectorAll('.f button').forEach(function(x){{x.setAttribute('aria-pressed',x===b)}});ap()}}}});
q.oninput=ap;</script></body></html>"""
    tmp = DONE / ".Checklist.tmp"
    tmp.write_text(page, encoding="utf-8")
    os.replace(tmp, DONE / "Checklist.html")


# ---------------------------------------------------------------- main loop
def main():
    once = "--once" in sys.argv
    for d in [INBOX, DONE] + [DONE / s for s in STATUS_DIRS.values()]:
        d.mkdir(parents=True, exist_ok=True)
    cfg = settings()
    keep_awake()
    print("=" * 62 + "\n  PROJECT RACE — Race mode\n  An up-to-date song database is the key success factor.\n" + "=" * 62)
    print(f"  Inbox:     {INBOX}\n  Checklist: {DONE / 'Checklist.html'}\n  Leave this window open. Close it (or press Ctrl+C) to stop.\n")
    db = load_db()
    with LOCK:
        write_checklist(sync_with_folders(db), cfg)
    try:
        import race_cloud
        race_cloud.Uploader(HERE, DONE, db, LOCK, sync_with_folders, save_db, log).start()
    except Exception as ex:
        log(f"Cloud upload unavailable: {ex}")
    idle_said = False
    while True:
        cfg = settings()
        if free_gb(HERE) < MIN_FREE_GB:
            log(f"Paused: less than {MIN_FREE_GB} GB free. Move finished songs off this computer.")
            time.sleep(300)
            continue
        now = time.time()
        folders = sorted((f for f in INBOX.iterdir() if f.is_dir() and not f.name.startswith((".", "_"))),
                         key=lambda f: f.stat().st_mtime)
        ready = []
        for f in folders:
            age = now - last_change(f)
            vid, lyr = pick(f)[:2]
            if age >= SETTLE and vid and lyr:
                ready.append(f)
            elif age >= INCOMPLETE_AFTER and (not vid or not lyr):
                ready.append(f)                                  # will be marked Failed with the reason
        if not ready:
            if not idle_said:
                log(f"Waiting for songs in Inbox ({len(folders)} folder(s) still being copied or incomplete)."
                    if folders else "Waiting for songs in Inbox.")
                idle_said = True
            with LOCK:
                write_checklist(sync_with_folders(db), cfg)
            if once:
                break
            time.sleep(30)
            continue
        idle_said = False
        f = ready[0]
        log(f"Making: {f.name}   ({len(folders) - 1} more in Inbox)")
        try:
            rec, key = process(f, cfg)
        except Exception as ex:                                  # never let one song stop the race
            rec, key = {"song": f.name, "note": f"Unexpected error: {ex}"}, "failed"
        rec["done"] = datetime.now().isoformat(timespec="seconds")
        dest = unique_dest(DONE / STATUS_DIRS[key], f.name)
        try:
            shutil.move(str(f), str(dest))
        except Exception as ex:
            log(f"  Could not move the folder ({ex}); leaving it in Inbox.")
            time.sleep(60)
            continue
        with LOCK:
            old = db.get(dest.name, {})
            rec["runs"] = old.get("runs", 0) + 1
            if old.get("cloud_key"):
                rec["cloud_key"] = old["cloud_key"]
                rec["cloud"] = "uploaded" if (old.get("cloud") == "uploaded" and key not in ("ready",)) else None
            db[dest.name] = rec
            save_db(sync_with_folders(db))
            write_checklist(db, cfg)
        log(f"  → {LABEL[key]}  ({rec.get('minutes', '?')} min)  {rec.get('note', '')[:90]}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nRace mode stopped.")
