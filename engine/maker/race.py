#!/usr/bin/env python3
"""
PROJECT RACE — karaoke video maker for Mac and Windows.  Version 3.4 (Nov 2026).
An up-to-date song database is the key success factor.

Give it a music video and a lyrics text file. It will:
  1. separate the vocals from the music (Demucs),
  2. align your lyrics to the singing, word by word (MMS forced aligner),
  3. burn karaoke lyrics with a word-by-word colour wipe into the video,
  4. fix the lyrics to this video: leave out rows that aren't sung, and listen to singing that has
     no lyrics (Whisper) to add a repeated part or the words heard,
  5. save the timing data and a lyrics check next to the video.
Also: KTV left/right audio (default), official 伴奏/原唱 files lined up automatically,
optional Hanyu Pinyin above Chinese characters (--pinyin).

Usage:
  .venv/bin/python race.py VIDEO LYRICS.txt [--title T] [--artist A] [options]
Run with --help for all options.
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, time, unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent

# ---------------------------------------------------------------- ffmpeg
def find_ffmpeg():
    if os.environ.get("FFMPEG") and Path(os.environ["FFMPEG"]).exists():
        return os.environ["FFMPEG"]
    saved = HERE / ".ffmpeg_path"
    if saved.exists():
        p = saved.read_text(encoding="utf-8-sig").strip()
        if p and Path(p).exists():
            return p
    w = shutil.which("ffmpeg")
    if not w:
        sys.exit("ffmpeg was not found. Run setup.sh first.")
    return w

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

FFMPEG = find_ffmpeg()
FFPROBE = str(Path(FFMPEG).with_name("ffprobe" + Path(FFMPEG).suffix))
if not Path(FFPROBE).exists():
    FFPROBE = shutil.which("ffprobe") or "ffprobe"
ENV = dict(os.environ)
ENV["PATH"] = str(Path(FFMPEG).parent) + os.pathsep + ENV.get("PATH", "")
# this process too: Whisper starts "ffmpeg" by name (whisper.load_audio) — without it every listening step
# failed with "[WinError 2] The system cannot find the file specified" where ffmpeg is not on the PATH
os.environ["PATH"] = ENV["PATH"]


def run(cmd, what, **kw):
    r = subprocess.run([str(c) for c in cmd], env=ENV, **kw)
    if r.returncode != 0:
        sys.exit(f"\n✖ {what} failed (exit code {r.returncode}). See the messages above.")
    return r


def step(msg):
    print(f"\n▶ {msg}", flush=True)


# ---------------------------------------------------------------- lyrics
HAN = r"\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
HAN_RE = re.compile(rf"[{HAN}]")
KANA_RE = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff\uff66-\uff9f]")

# Scripts written without spaces between words: every character (with its marks) is its own unit.
CLUSTER_RANGES = (
    (0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xF900, 0xFAFF),      # Chinese characters
    (0x3040, 0x30FF), (0x31F0, 0x31FF), (0xFF66, 0xFF9F),      # Japanese kana
    (0xAC00, 0xD7AF), (0x1100, 0x11FF),                        # Korean hangul
    (0x0E00, 0x0E7F), (0x0E80, 0x0EFF),                        # Thai, Lao
    (0x1780, 0x17FF), (0x1000, 0x109F),                        # Khmer, Myanmar
)
WIDE_RANGES = CLUSTER_RANGES[:8]                                # full-width scripts for line length
LEADING_VOWELS = set("\u0e40\u0e41\u0e42\u0e43\u0e44\u0ec0\u0ec1\u0ec2\u0ec3\u0ec4")


def _in(ch, ranges):
    o = ord(ch)
    return any(a <= o <= b for a, b in ranges)


def is_mark(ch):
    return unicodedata.category(ch)[0] == "M"


def is_cluster_char(ch):
    return _in(ch, CLUSTER_RANGES)


def is_word_char(ch):
    return unicodedata.category(ch)[0] in "LNM" or ch in "'’"


def has_words(text):
    return any(is_word_char(c) for c in text)


def token_spans(line):
    """(start, end) of each alignable unit: a word in spaced scripts, a character cluster otherwise."""
    spans, i, n = [], 0, len(line)
    while i < n:
        ch = line[i]
        if is_cluster_char(ch) and not is_mark(ch):
            j = i + 1
            if ch in LEADING_VOWELS and j < n and is_cluster_char(line[j]):
                j += 1                                          # Thai/Lao vowel written before its consonant
            while j < n and (is_mark(line[j]) or line[j] in "\u0e3a\u0e47\u0e48\u0e49\u0e4a\u0e4b\u0e4c\u0e4d\u0e4e"):
                j += 1
            spans.append((i, j))
            i = j
        elif is_word_char(ch) and not is_mark(ch):
            j = i + 1
            while j < n and is_word_char(line[j]) and not (is_cluster_char(line[j]) and not is_mark(line[j])):
                j += 1
            spans.append((i, j))
            i = j
        else:
            i += 1
    return spans


CREDIT_RE = re.compile(
    r"^\s*(作词|作詞|作曲|编曲|編曲|制作人?|製作人?|监制|監製|演唱|原唱|词|詞|曲|和声|和聲|混音|"
    r"歌名|歌曲名[称稱]?|歌曲|歌手|专辑|專輯|"
    r"lyrics?|lyricist|lyrics by|composer|composed by|music( by)?|written by|arrange[dr]?( by)?|"
    r"producer|produced by|singer|penulis lirik|lirik|komposer|gubahan|penyanyi)\s*[:：/]", re.I)
LABEL_RE = re.compile(
    r"^\s*[\[(（【<]?\s*(verse|chorus|pre-?chorus|bridge|intro|outro|hook|refrain|interlude|rap|"
    r"副歌|主歌|间奏|間奏|前奏|尾奏|桥段|橋段|独白|獨白|korus|ulang)\s*\d*\s*[\])）】>]?\s*[:：]?\s*$", re.I)
REPEAT_RE = re.compile(r"(^|\s|[(（\[])(x\s*\d|\d\s*x|×\s*\d|repeat|重复|重複|ulang)", re.I)


def _stars(s):
    return "*" * len(s)


# rude words -> first letter + *, same length (the wipe timing per letter stays right):
# fuck f***, fucking f**king (the team's way: the k and the ending stay), shit s***, shitty s***ty, ...
_RUDE = [
    (re.compile(r"(?i)(f)(uck)(?![a-z])"), lambda m: m.group(1) + _stars(m.group(2))),
    (re.compile(r"(?i)(f)(uc)(k[a-z]+)"), lambda m: m.group(1) + _stars(m.group(2)) + m.group(3)),
    (re.compile(r"(?i)(?:\b|(?<=bull)|(?<=horse)|(?<=dip))(s)(hit)"), lambda m: m.group(1) + _stars(m.group(2))),
    (re.compile(r"(?i)\b(b)(itch)"), lambda m: m.group(1) + _stars(m.group(2))),
    (re.compile(r"(?i)\b(a)(sshole)"), lambda m: m.group(1) + _stars(m.group(2))),
    (re.compile(r"(?i)\b(a)(ss)\b"), lambda m: m.group(1) + _stars(m.group(2))),
    (re.compile(r"(?i)\b(n)(igg)(a|as|az|er|ers)\b"), lambda m: m.group(1) + _stars(m.group(2) + m.group(3))),
    (re.compile(r"(?i)\b(c)(unt)"), lambda m: m.group(1) + _stars(m.group(2))),
    (re.compile(r"(?i)\b(p)(ussy)(?!cat|foot|willow)"),lambda m: m.group(1) + _stars(m.group(2))),
    (re.compile(r"(?i)\b(d)(ick)(s|head)?\b"), lambda m: m.group(1) + _stars(m.group(2)) + (m.group(3) or "")),
]


def censor(text):
    out = text
    for rx, fn in _RUDE:
        out = rx.sub(fn, out)
    return out


def censor_lines(L):
    """Every word and line text through censor(); returns (L, number of words changed)."""
    n = 0
    for l in L:
        for w in l.get("words", []):
            t = w.get("text", "")
            c = censor(t)
            if c != t:
                w["text"] = c
                n += 1
        if "text" in l:
            l["text"] = censor(l["text"])
    return L, n


def read_text(path):
    """A lyrics file as text: UTF-8 / UTF-16, or GBK / Big5 as LRC files from Chinese sites often are.
    None when it cannot be read."""
    raw = Path(path).read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return fix_radicals(raw.decode("utf-16"))
    for enc in ("utf-8-sig", "gb18030", "big5"):
        try:
            return fix_radicals(raw.decode(enc))
        except UnicodeDecodeError:
            continue
    return None


# Chinese characters copied from a PDF often come as "radical" look-alikes: ⼀ ⼈ ⼼ ⼿ ⽇ ⾥ ⾯ (U+2E80-2FDF)
# look the same as 一 人 心 手 日 里 面 but are other characters, and were dropped from the lyrics
# (开开⼼⼼的度过每⼀秒 -> 开开的度过每秒). They become the real characters.
_RADICALS = {c: unicodedata.normalize("NFKC", chr(c)) for c in range(0x2E80, 0x2FE0)
             if unicodedata.normalize("NFKC", chr(c)) != chr(c)}


def fix_radicals(text):
    return text.translate(_RADICALS) if text else text


LRC_TIME_RE = re.compile(r"\[(\d{1,3}):(\d{1,2}(?:[.:]\d{1,3})?)\]")


def _name_tokens(s):
    """Words of a title / singer, for comparing: lower case, simplified Chinese, one token per Chinese
    character, what is in brackets kept apart."""
    try:
        from opencc import OpenCC
        s = OpenCC("t2s").convert(s)
    except Exception:
        pass
    # accents off (ADÉLA = adela), Thai / Tamil words as whole runs
    s = "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))
    s = unicodedata.normalize("NFC", s)
    return re.findall(r"[a-z0-9]+|[฀-๿]+|[஀-௿]+|[぀-ヿ㐀-鿿가-힯]", s)


# words a title row can have that are neither title nor singer
TITLE_FILLER = {"explicit", "feat", "ft", "featuring", "official", "music", "video", "mv", "live", "remix", "version",
                "ver", "audio", "lyrics", "lyric", "edit", "radio", "clean", "acoustic", "拼", "音", "华", "语", "英",
                "x", "with", "and", "the", "演", "唱", "歌", "词"}


def is_title_row(s, names):
    """Is this LRC row only the song's name and singer ("CAN'T SAY (Explicit) - Travis Scott", "The Good Life -
    Weezer (威瑟乐队)", "飞瀑而下 - 孙燕姿")? names: the LRC's [ti:] / [ar:] / [al:] and the file name. Such a row
    is put at 0:00 by lyric sites; it is not sung."""
    known = set()
    for n in names:
        known.update(_name_tokens(n or ""))
    if not known:
        return False
    toks = _name_tokens(re.sub(r"[(（\[【][^)）\]】]*[)）\]】]", " ", s))      # (Explicit) (威瑟乐队) left out
    toks = [t for t in toks if t not in TITLE_FILLER or t in known]
    if not toks:
        return False
    hit = sum(t in known for t in toks)
    # "歌名 - 歌手" always has the dash ("求真(…)-周深" without spaces too): a first sung line that is just
    # the title ("The good life") stays
    return bool(re.search(r"[-–—]", s)) and hit >= 2 and hit / len(toks) >= 0.85


def lrc_rows(text, file_name=""):
    """An LRC file's sung rows in time order: [(seconds, text)]. A row with several time tags
    ("[00:30.10][01:45.20]chorus", how LRC writes a repeat) comes once per tag; word tags (<00:12.34>,
    [00:12.34] inside a row) and tags like [ti:…] / [offset:…] are left out; a second row under the
    same time in another script (a translation) is left out. None when the text is not an LRC."""
    rows, n_timed, off = [], 0, 0.0
    m = re.search(r"\[offset:\s*([+-]?\d+)\s*\]", text, re.I)
    if m:
        off = int(m.group(1)) / 1000.0
    for line in text.splitlines():
        tags, rest = [], line.strip()
        while True:
            m = LRC_TIME_RE.match(rest)
            if not m:
                break
            tags.append(int(m.group(1)) * 60 + float(m.group(2).replace(":", ".")))
            rest = rest[m.end():].lstrip()
        if not tags:
            continue
        n_timed += 1
        rest = re.sub(r"<\d{1,3}:\d{1,2}(?:[.:]\d{1,3})?>", "", rest)          # word times (enhanced LRC)
        rest = LRC_TIME_RE.sub("", rest).strip()
        if not rest:
            continue                                                             # an instrumental marker
        for t in tags:
            rows.append((max(0.0, t - off), rest))
    if n_timed < 3:
        return None
    rows.sort(key=lambda r: r[0])
    # the song's name and singer as the first row(s) (lyric sites put "歌名 - 歌手" at 0:00): not sung
    names = [m.group(1) for m in re.finditer(r"\[(?:ti|ar|al)\s*:\s*([^\]]*)\]", text, re.I)]
    if file_name:
        names += [p for p in re.split(r"\s+-\s+", file_name) if p.strip()]
    # ... and the info block lyric sites put before the song: "专辑名称：…", "吉他：…", "项目统筹：…",
    # "shi :…" (a romanized 詞). Only at the very start; singer marks (男：/ 女：/ 合：) stay.
    info = re.compile(r"^\s*([^\s：:]{1,12}|[A-Za-z][A-Za-z ./&]{0,24})\s*(：|\s:)\s*\S")
    singer_mark = re.compile(r"^\s*[(（]?\s*(男|女|合|男女|男\+女|all|both|m|f)\s*[)）]?\s*[：:]", re.I)
    while rows and len(rows) > 3 and (is_title_row(rows[0][1], names)
                                      or (info.match(rows[0][1]) and not singer_mark.match(rows[0][1]))):
        rows = rows[1:]
    # the LRC's own romanization is never used: Project Race makes its own (Studio, Dec 2026)
    rows = [(t, strip_rom_brackets(s)) for t, s in rows]                         # 君の声 (kimi no koe)
    script = lambda s: "han" if HAN_RE.search(s) else ("latin" if re.search(r"[A-Za-z]", s) else "other")
    out = []
    for t, s in rows:
        if out and abs(out[-1][0] - t) < 0.01 and script(out[-1][1]) != script(s):
            continue                                                             # a translation / romanization under it
        if out and not native_script(s) and native_script(out[-1][1]) and t - out[-1][0] < 15 \
                and looks_like_rom(s, out[-1][1]):
            continue                                                             # its romanization, with a time of its own
        out.append((t, s))
    return out


def native_script(s):
    """True when a lyric line is written in a script that gets a romanization (Chinese, Japanese, Korean, Thai,
    Tamil), not in Latin letters."""
    return bool(HAN_RE.search(s) or KANA_RE.search(s) or HANGUL_RE.search(s) or THAI_RE.search(s) or TAMIL_RE.search(s))


def own_rom(s):
    """Project Race's own romanizations of a line (letters only, for comparing): [] when it has none. A line
    of kanji / hanzi only gets both the Japanese reading and the pinyin (which one it is cannot be told)."""
    out = []

    def ja():
        global _kakasi
        if _kakasi is None:
            import pykakasi
            _kakasi = pykakasi.kakasi()
        return " ".join(p["hepburn"] for p in _kakasi.convert(s))
    try:
        if KANA_RE.search(s):
            out.append(ja())
        elif HANGUL_RE.search(s):
            out.append(" ".join(korean_rr(c) or c for c in s))
        elif THAI_RE.search(s):
            out.append(" ".join(thai_rom(x) for x in thai_syllables(s)))
        elif TAMIL_RE.search(s):
            out.append(" ".join(tamil_rom(x) for x in s.split()))
        elif HAN_RE.search(s):
            out.append(" ".join(p for p in line_pinyin(s) if p))
            try:
                out.append(ja())
            except Exception:
                pass
    except Exception:
        pass
    # tone marks off (gēn wǒ -> gen wo), and the line's own Latin words kept in place (跟我一起HIGH)
    plain = lambda r: re.sub(r"[^a-z]", "", "".join(c for c in unicodedata.normalize("NFKD", r.lower())
                                                    if not unicodedata.combining(c)))
    latin = re.sub(r"[^a-z]", "", s.lower())
    return [plain(r) + latin for r in out if r]


def looks_like_rom(latin, src):
    """Is this Latin-letter text a romanization of src (sounds like Project Race's own, at least 60 %)?"""
    from difflib import SequenceMatcher
    a = re.sub(r"[^a-z]", "", latin.lower())
    if len(a) < 2:
        return False
    return any(SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.6 for b in own_rom(src))


def strip_rom_brackets(s):
    """'君の声 (kimi no koe)' -> '君の声': a bracketed romanization after a line in another script goes."""
    if not native_script(s):
        return s
    m = re.search(r"\s*[（(\[]\s*([A-Za-z][A-Za-z\s'’\-.,!?]*)\s*[)）\]]\s*$", s)
    if m and looks_like_rom(m.group(1), s[:m.start()]):
        return s[:m.start()].rstrip()
    return s


def read_credits(path):
    """Composer / lyricist from credit lines at the top of a lyrics file ("作词：…", "Composer: …",
    "Lirik: …"), for the opening card. LRC time tags in front of them are fine."""
    try:
        text = read_text(path) or ""
    except Exception:
        return {}
    got = {}
    for l in text.splitlines()[:40]:
        l = LRC_TIME_RE.sub("", l)
        m = re.match(r"^\s*(作词|作詞|词|詞|lyrics?( by)?|lyricist|lirik|penulis lirik|作曲|曲|composer|composed by|"
                     r"music( by)?|komposer|gubahan)\s*[:：/]\s*(.+?)\s*$", l, re.I)
        if not m:
            continue
        lab, val = m.group(1).lower(), m.group(4)
        key = "lyricist" if lab in ("作词", "作詞", "词", "詞", "lirik", "penulis lirik", "lyricist") or lab.startswith("lyric") \
            else "composer"
        got.setdefault(key, val)
    return got


# ---------------------------------------------------------------- song facts looked up online
# Only the singer / song names are sent (to Wikidata and Genius, both public); the answers are kept in
# work/song_facts.json so each song is looked up once. Without internet everything still works.
_FACTS_FILE = Path(__file__).resolve().parent / "work" / "song_facts.json"
_WEB_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ProjectRace/3.4"


def _facts():
    try:
        return json.loads(_FACTS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_fact(key, val):
    try:
        d = _facts()
        d[key] = val
        _FACTS_FILE.parent.mkdir(parents=True, exist_ok=True)
        _FACTS_FILE.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def _web_json(url, tries=3):
    import time, urllib.request
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": _WEB_UA})
            with urllib.request.urlopen(req, timeout=10) as r:
                return json.loads(r.read().decode("utf-8", "ignore"))
        except Exception as ex:
            if "429" in str(ex) or "503" in str(ex):
                time.sleep(3 * (k + 1))                    # asked to slow down: wait and try again
                continue
            if k == tries - 1:
                raise
            time.sleep(1)
    raise RuntimeError("no answer")


def singer_names(singers):
    """'Tiara Andini, Arsy Widianto' / 'Ayra Starr ft. ZAYN' / 'A、B & C' -> the separate singers."""
    s = re.sub(r"\s*[（(]\s*(feat|ft)\.?\s*", ", ", singers or "", flags=re.I)
    s = re.sub(r"[)）]", "", s)
    parts = re.split(r"\s*(?:,|、|&|/|\+|\bx\b|\band\b|\bfeat\.?|\bft\.?|\bwith\b|\bdan\b)\s*", s, flags=re.I)
    return [p.strip() for p in parts if p and p.strip() and len(p.strip()) > 1]


def title_and_feat(title):
    """'HEAVEN BABY FT. ZAYN' -> ('HEAVEN BABY', ['ZAYN']); 'MISS ME (ORCHESTRAL)' -> ('MISS ME', [])."""
    feat = []
    m = re.search(r"[\s(（]+(?:feat\.?|ft\.?|featuring)\s+([^)）]+)[)）]?", title or "", flags=re.I)
    t = title or ""
    if m:
        feat = singer_names(m.group(1))
        t = t[:m.start()]
    t = re.sub(r"\s*[(（\[【][^)）\]】]*[)）\]】]", "", t).strip()     # (ORCHESTRAL), (PINYIN), [Live]
    return t or (title or "").strip(), feat


def singer_gender(name):
    """'male' / 'female' / 'group' / None, from Wikidata (a person who is a singer / musician)."""
    import urllib.parse
    key = "gender:" + name.lower()
    d = _facts()
    if key in d:
        return d[key]
    g = None
    try:
        s = _web_json("https://www.wikidata.org/w/api.php?action=wbsearchentities&format=json&language=en"
                      "&type=item&limit=7&search=" + urllib.parse.quote(name))
        ids = [x["id"] for x in s.get("search", [])]
        if ids:
            e = _web_json("https://www.wikidata.org/w/api.php?action=wbgetentities&format=json"
                          "&props=claims|descriptions&languages=en&ids=" + "|".join(ids))["entities"]
            for i in ids:
                c = e.get(i, {}).get("claims", {})
                desc = e.get(i, {}).get("descriptions", {}).get("en", {}).get("value", "").lower()
                inst = [x["mainsnak"].get("datavalue", {}).get("value", {}).get("id") for x in c.get("P31", [])]
                if "Q5" in inst:
                    if not re.search(r"sing|music|rapper|songwriter|artist|band|vocal|idol|actor|actress|producer", desc):
                        continue
                    sx = [x["mainsnak"].get("datavalue", {}).get("value", {}).get("id") for x in c.get("P21", [])]
                    g = "male" if "Q6581097" in sx else "female" if "Q6581072" in sx else None
                    break
                if any(q in inst for q in ("Q215380", "Q5741069", "Q2088357", "Q9212979", "Q281643")) or \
                        re.search(r"\b(band|group|duo|trio)\b", desc):
                    # a boy group sings as men, a girl group as women (ENHYPEN: "South Korean boy band")
                    g = "male" if re.search(r"\bboy (band|group)\b", desc) else \
                        "female" if re.search(r"\bgirl (band|group)\b", desc) else "group"
                    break
    except Exception:
        return None                                        # no internet: not saved, tried again next time
    _save_fact(key, g)
    return g


def song_credits(singers, title):
    """{'composer': ..., 'lyricist': ...} from Genius (writers; composer / lyricist when Genius lists them
    apart), or {} when the song isn't found."""
    import urllib.parse
    names = singer_names(singers)
    key = "credits:" + (names[0] if names else singers).lower() + "|" + title.lower()
    d = _facts()
    if d.get(key):                                         # a "not found" is not kept: tried again next time
        return d[key]
    got = {}
    from difflib import SequenceMatcher

    def near(a, b):                                        # small spelling slips: MICHEAL / Michael, ROOMATES
        return a and b and (a in b or b in a or SequenceMatcher(None, a, b).ratio() >= 0.8)
    try:
        q = f"{names[0] if names else singers} {title}"
        s = _web_json("https://genius.com/api/search/multi?q=" + urllib.parse.quote(q))
        want_t = re.sub(r"[^\w]+", "", title.lower())
        want_a = [re.sub(r"[^\w]+", "", n.lower()) for n in names] or [re.sub(r"[^\w]+", "", singers.lower())]
        for sec in s["response"]["sections"]:
            if sec.get("type") != "song":
                continue
            for h in sec.get("hits", [])[:5]:
                r = h["result"]
                an_raw = r.get("artist_names", "")
                if an_raw.lower().startswith("genius"):    # Genius translation pages
                    continue
                an = re.sub(r"[^\w]+", "", an_raw.lower())
                tt = re.sub(r"[^\w]+", "", re.sub(r"\s*[(\[].*?[)\]]", "", r.get("title", "")).lower())
                if not any(near(a, an) for a in want_a) or not near(want_t, tt):
                    continue
                song = _web_json(f"https://genius.com/api/songs/{r['id']}")["response"]["song"]
                writers = [w["name"] for w in song.get("writer_artists", [])]
                comp, lyr = [], []
                for cp in song.get("custom_performances", []):
                    lab = cp.get("label", "").lower()
                    who = [x["name"] for x in cp.get("artists", [])]
                    if re.search(r"compos|music|作曲|曲", lab):
                        comp += who
                    if re.search(r"lyric|作词|词|lirik", lab):
                        lyr += who
                comp, lyr = comp or writers, lyr or writers
                if comp or lyr:
                    got = {"composer": "、".join(dict.fromkeys(comp)), "lyricist": "、".join(dict.fromkeys(lyr))}
                break
            break
    except Exception:
        return {}                                          # no internet: not saved, tried again next time
    if got:
        _save_fact(key, got)
    return got


def credit_names(s):
    """'A, B / C & D' typed with any keyboard -> 'A、B、C、D' as the opening card shows several names."""
    parts = re.split(r"\s*(?:,|，|;|；|/|／|&|＋|\+|、)\s*", (s or "").strip())
    return "、".join(p for p in parts if p)


def fill_credits(a, lyrics_path=None):
    """Composer / lyricist for the opening card, settled before the long work starts: typed on the command
    line > written at the top of the lyrics .txt > looked up online > asked in the window (only when someone
    is there to answer; a batch run never waits). What was typed is kept, so a re-make finds it again."""
    if lyrics_path is not None:
        cr_ = read_credits(lyrics_path)
        a.composer = a.composer or cr_.get("composer", "")
        a.lyricist = a.lyricist or cr_.get("lyricist", "")
    a.composer, a.lyricist = credit_names(a.composer), credit_names(a.lyricist)
    np_ = [p.strip() for p in re.split(r"\s+[-–]\s+", a.name or "")]
    if (a.composer and a.lyricist) or len(np_) < 3:
        return
    singer, title = a.artist or np_[0], title_and_feat(a.title or np_[1])[0]
    if os.environ.get("RACE_WEB", "1") == "1":
        try:
            sc_ = song_credits(singer, title)
            a.composer = a.composer or sc_.get("composer", "")
            a.lyricist = a.lyricist or sc_.get("lyricist", "")
            if sc_:
                print(f"  Composer: {a.composer or '-'}   Lyricist: {a.lyricist or '-'}   (looked up on Genius)")
        except Exception as ex:
            print(f"  (composer / lyricist look-up skipped: {ex})")
    a.composer, a.lyricist = credit_names(a.composer), credit_names(a.lyricist)
    if a.composer and a.lyricist:
        return
    asked = False
    try:
        can_ask = sys.stdin is not None and sys.stdin.isatty() and os.environ.get("RACE_ASK", "1") == "1"
    except Exception:
        can_ask = False
    if can_ask:
        print("")
        print(f"  找不到这首歌的作曲／作词：{singer} - {title}")
        print("  请填上（几个人用逗号 , 隔开）。不知道就直接按 Enter，抬头文字就不放。")
        try:
            if not a.composer:
                a.composer = credit_names(input("    作曲 Composer: "))
            if not a.lyricist:
                a.lyricist = credit_names(input("    作词 Lyricist: "))
            asked = True
        except (EOFError, KeyboardInterrupt):
            pass
        if asked and (a.composer or a.lyricist):
            names = singer_names(singer)
            _save_fact("credits:" + (names[0] if names else singer).lower() + "|" + title.lower(),
                       {"composer": a.composer, "lyricist": a.lyricist})
    if not (a.composer and a.lyricist) and not asked:
        print("  ⚠ CREDITS MISSING: composer / lyricist not found online. Write  作曲：…  and  作词：…  at the top "
              "of the lyrics .txt and make it again, or type them when asked.")


def review_card(a):
    """Re-make from a .kas: show what the opening card will say and let it be changed (Enter = keep).
    Only when someone is at the window; changed composer / lyricist are remembered for this song."""
    try:
        if not (sys.stdin is not None and sys.stdin.isatty() and os.environ.get("RACE_ASK", "1") == "1"):
            return
    except Exception:
        return
    np_ = [p.strip() for p in re.split(r"\s+[-–]\s+", a.name or "")]
    song = a.title or (np_[1] if len(np_) >= 3 else (a.name or ""))
    singer = a.artist or (np_[0] if len(np_) >= 3 else "")
    print("")
    print("  抬头文字 Opening card:")
    print(f"    歌名 Song     : {song.upper()}")
    print(f"    歌星 Singer   : {singer or '-'}")
    print(f"    作曲 Composer : {a.composer or '-'}")
    print(f"    作词 Lyricist : {a.lyricist or '-'}")
    try:
        ans = input("  抬头文字要改吗？直接按 Enter = 不用改，打 1 = 改: ").strip()
        if ans != "1":
            return
        print("  每一项：直接按 Enter = 不改；几个人用逗号 , 隔开")
        v = input(f"    歌名 Song [{song.upper()}]: ").strip()
        if v:
            a.title = v
        v = input(f"    歌星 Singer [{singer}]: ").strip()
        if v:
            a.artist = v
        old = (a.composer, a.lyricist)
        v = input(f"    作曲 Composer [{a.composer}]: ").strip()
        if v:
            a.composer = credit_names(v)
        v = input(f"    作词 Lyricist [{a.lyricist}]: ").strip()
        if v:
            a.lyricist = credit_names(v)
    except (EOFError, KeyboardInterrupt):
        return
    if (a.composer, a.lyricist) != old and len(np_) >= 3:
        names = singer_names(np_[0])
        t_ = title_and_feat(np_[1])[0]
        _save_fact("credits:" + (names[0] if names else np_[0]).lower() + "|" + t_.lower(),
                   {"composer": a.composer, "lyricist": a.lyricist})
    print("  OK — 抬头文字会用新的。")


def read_lyrics(path):
    text = read_text(path)
    if text is None:
        sys.exit("✖ Couldn't read the lyrics file. Save it as UTF-8 text and try again.")
    # an LRC (from KuGou, NetEase, QQ Music, LRCLIB…): its rows in time order, a repeated chorus written
    # with two time tags becomes two rows
    global LRC_TIMES, LRC_WORDS
    LRC_TIMES = None
    LRC_WORDS = lrc_word_stream(text)
    lrc = lrc_rows(text, Path(path).stem)
    times = []
    if lrc:
        text = "\n".join(s for _, s in lrc)
        if Path(path).suffix.lower() == ".lrc" or len(lrc) >= 5:
            print(f"  LRC lyrics: {len(lrc)} timed rows read (in time order, repeats written out)")
    lines, repeats = [], []
    for k, l in enumerate(text.splitlines()):
        t_lrc = lrc[k][0] if lrc and k < len(lrc) else None
        l = re.sub(r"\[\d+:\d+(?:[.:]\d+)?\]", "", l).strip()      # drop LRC timestamps
        # apostrophe look-alikes copied from websites (It′s, it´s, itʼs) -> a real apostrophe, so "It′s"
        # stays one word on screen and for the AI
        l = re.sub(r"(?<=\w)[′´ʼ`‘＇](?=\w)", "’", l)
        if l.startswith("#"):                                       # notes, e.g. in "... lyrics used.txt"
            continue
        if not l or CREDIT_RE.match(l) or LABEL_RE.match(l) or re.fullmatch(r"[\[【][^\]】]*[\]】]", l):
            continue
        # "Halsey：" / "Big Sean:" alone on a row: who sings the next part (a singer of this song), not sung
        m_ = re.fullmatch(r"[\[(（【]?\s*([^：:\])）】]{1,30}?)\s*[\])）】]?\s*[：:]", l)
        if m_ and set(_name_tokens(m_.group(1))) <= set(_name_tokens(Path(path).stem)):
            continue
        if REPEAT_RE.search(l):
            repeats.append(l)
            l = re.sub(r"[\[(（【]?\s*(x\s*\d|\d\s*x|×\s*\d|repeat|重复|重複|ulang)[^\])）】]*[\])）】]?", " ", l, flags=re.I)
            l = LABEL_RE.sub("", l)
            l = re.sub(r"[\[(（【]\s*(verse|chorus|bridge|hook|副歌|主歌|korus)\s*\d*\s*[\])）】]", " ", l, flags=re.I).strip()
            if not has_words(l) or LABEL_RE.match(l):
                continue
        lines.append(l)
        times.append(t_lrc)
    # a .txt that starts with "歌手 - 歌名" (copied from a lyrics site): that row is not sung
    if not lrc and len(lines) > 3 and is_title_row(lines[0], re.split(r"\s+-\s+", Path(path).stem)):
        print(f"  Left out the first row (the song's name, not sung): {lines[0]}")
        lines, times = lines[1:], times[1:]
    if not lines:
        sys.exit("✖ The lyrics file is empty.")
    if lrc and all(t is not None for t in times):
        LRC_TIMES = list(zip(lines, times))           # each row with when the LRC says it is sung
    if repeats:
        print("\n⚠ These lyric rows mention a repeat. Sections that are sung again must be written out in full,")
        print("  otherwise the timing after them will be wrong:")
        for r in repeats[:5]:
            print("   ", r[:50])
    return lines


JAPANESE = False          # set by align() when the lyrics contain kana
LRC_TIMES = None          # [(row, seconds)] when the lyrics came from an LRC (set by read_lyrics)
LRC_WORDS = None          # [(word, start, end)] of an LRC timed word by word (set by read_lyrics)


def _wkey(s):
    return re.sub(r"[\W_]+", "", (s or "").lower())


def lrc_word_stream(text):
    """The words of an LRC timed word by word ("[00:01.38]I'm [00:01.60]freezing ...", as LDDC / KuGou /
    QQ Music write them; also <00:01.38> tags), in time order: [(word, start, end)]. None when the LRC has
    no word times (only one time per row) or is not an LRC."""
    out = []
    for line in (text or "").splitlines():
        s = line.strip()
        m = LRC_TIME_RE.match(s)
        if not m:
            continue
        s = s.replace("<", "[").replace(">", "]")
        tags = list(re.finditer(r"\[(\d{1,3}):(\d{1,2}(?:[.:]\d{1,3})?)\]([^\[]*)", s))
        if len(tags) < 3:
            continue                                    # a row with one time: no word times
        tt = [int(g.group(1)) * 60 + float(g.group(2).replace(":", ".")) for g in tags]
        for k, g in enumerate(tags):
            w = g.group(3).strip()
            if not _wkey(w):
                continue
            end = next((tt[j] for j in range(k + 1, len(tt)) if tt[j] > tt[k]), tt[k] + 0.3)
            out.append((w, tt[k], end))
    if len(out) < 20:
        return None
    out.sort(key=lambda x: x[1])
    return out


def _heard_hits(ws, heard, near=0.6):
    """How many of these words the listening AI heard (the same or a close word) within near s of their start."""
    import difflib
    n = 0
    for w in ws:
        k = _wkey(w["text"])
        if not k:
            continue
        for hk, ht in heard:
            if abs(ht - w["start"]) <= near and (hk == k or (len(k) > 1 and len(hk) > 1 and
                                                          difflib.SequenceMatcher(None, k, hk).ratio() >= 0.6)):
                n += 1
                break
    return n


def heard_words(work):
    """The listening AI's words with their times [(key, start)], [] when there are none."""
    try:
        f = sorted(Path(work).glob("heard_full_*.json"))
        return [(_wkey(x[0]), float(x[1])) for x in json.loads(f[0].read_text(encoding="utf-8"))
                if isinstance(x, list) and _wkey(x[0])] if f else []
    except Exception:
        return []


def lrc_word_fix(L, max_off=1.0, heard=None):
    """Lines the timing AI got wrong, timed from the LRC's own word times instead (Studio, Dec 2026). The
    words of the screen lines are matched to the LRC's words in order; the shift between the LRC and this
    video is the median difference (an MV with a longer intro). A line whose matched words are more than
    max_off s (median) away from LRC + shift gets the LRC's times. Only an LRC that fits this video (a good
    share of the words within 0.3 s) is used. (PINKPANTHERESS - STATESIDE: the listening AI heard "what what"
    and "ha ha" for 0:40-1:52; 73 of 116 rows were guessed, the LRC had every word right, 6.5 s earlier.)
    Returns (L, number of lines retimed)."""
    import difflib
    import statistics
    S = LRC_WORDS
    if not S:
        return L, 0
    ours = [(li, wi, _wkey(w["text"])) for li, l in enumerate(L) for wi, w in enumerate(l["words"])
            if _wkey(w["text"])]
    if len(ours) < 20:
        return L, 0
    sm = difflib.SequenceMatcher(None, [o[2] for o in ours], [_wkey(s[0]) for s in S], autojunk=False)
    pair = {}
    for a0, b0, n in sm.get_matching_blocks():
        if n < 3:
            continue                                     # a lone "my" / "life" matched by chance
        for k in range(n):
            li, wi, _ = ours[a0 + k]
            pair[(li, wi)] = S[b0 + k]
    if len(pair) < 0.4 * len(ours):
        return L, 0
    d = [L[li]["words"][wi]["start"] - s[1] for (li, wi), s in pair.items()]
    off = statistics.median(d)
    good = sum(abs(x - off) <= 0.3 for x in d)
    if good < 30 or good < 0.3 * len(d):
        return L, 0
    # 1. each line's times from the LRC, where its LRC words are one run in order, sung in a line's time
    #    (not a title row's words picked from all over the song)
    cand = {}
    for li, l in enumerate(L):
        ws = l["words"]
        m = [wi for wi in range(len(ws)) if (li, wi) in pair]
        if not m or len(m) < max(1, 0.6 * len(ws)):
            continue
        ts_ = [pair[(li, wi)][1] for wi in m]
        if any(b < a for a, b in zip(ts_, ts_[1:])) or ts_[0] + off < 0 or \
                ts_[-1] - ts_[0] > min(12.0, 2 * (ws[-1]["end"] - ws[0]["start"]) + 2) or \
                any(b - a > 4.0 for a, b in zip(ts_, ts_[1:])):
            continue
        nw = [dict(w) for w in ws]
        for wi in m:
            _, s0, e0 = pair[(li, wi)]
            nw[wi]["start"], nw[wi]["end"] = round(s0 + off, 3), round(e0 + off, 3)
        for wi in range(len(nw)):                      # words with no LRC match: in the gap between neighbours
            if (li, wi) in pair:
                continue
            p = max((j for j in m if j < wi), default=None)
            q = min((j for j in m if j > wi), default=None)
            if p is not None and q is not None:
                k_, n_ = wi - p, q - p
                t0, t1 = nw[p]["end"], nw[q]["start"]
                nw[wi]["start"] = round(t0 + (t1 - t0) * (k_ - 1) / n_, 3)
                nw[wi]["end"] = round(t0 + (t1 - t0) * k_ / n_, 3)
            else:
                j = p if p is not None else q
                dt = nw[j]["start"] - ws[j]["start"]
                nw[wi]["start"], nw[wi]["end"] = round(ws[wi]["start"] + dt, 3), round(ws[wi]["end"] + dt, 3)
        for k_ in range(len(nw) - 1):                  # never past the next word
            nw[k_]["end"] = min(nw[k_]["end"], nw[k_ + 1]["start"])
        dev = statistics.median(abs(ws[wi]["start"] - pair[(li, wi)][1] - off) for wi in m)
        cand[li] = (nw, dev)
    # 2. lines clearly away from the LRC (max_off s) take its times — unless the listening AI heard the line's
    #    words at the old times (SHY MARTIN "We don't do no": the AI was right, the LRC 1 s late)
    use = set()
    for li, (nw, dev) in cand.items():
        if dev <= max_off:
            continue
        if heard:
            ho, hn = _heard_hits(L[li]["words"], heard), _heard_hits(nw, heard)
            if ho > hn or (ho == hn and ho >= max(1, 0.5 * len(L[li]["words"]))):
                continue
        use.add(li)
    # 3. lines in the wrong order next to the moved ones move too (when the LRC has them), until all are in
    #    order (PINKPANTHERESS - STATESIDE: "Ha ha" heard among the AI's "ha ha"s stayed 30 s late)
    #    A line the LRC can't time ("Mwah", "Boy": one word) moves as much as the moved line next to it.
    start = lambda li: (cand[li][0] if li in use else L[li]["words"])[0]["start"] if L[li]["words"] else None
    for _ in range(len(L)):
        more = {}
        for li in use:
            for nb, bad in ((li - 1, lambda t, s_: t > s_), (li + 1, lambda t, s_: t < s_)):
                if 0 <= nb < len(L) and nb not in use and nb not in more and L[nb]["words"] and \
                        bad(start(nb), start(li)):
                    if nb not in cand:
                        dt = start(li) - L[li]["words"][0]["start"]
                        more[nb] = ([dict(w, start=round(w["start"] + dt, 3), end=round(w["end"] + dt, 3))
                                     for w in L[nb]["words"]], 0.0)
                    else:
                        more[nb] = None
        if not more:
            break
        for nb, c in more.items():
            if c is not None:
                cand[nb] = c
            use.add(nb)
    # a run of such lines that does not fit where its neighbour's shift puts it (a repeat the lyrics file has
    # and the LRC doesn't) goes, as it was spaced, into the gap between the lines around it
    lone = {li for li in use if not any((li, wi) in pair for wi in range(len(L[li]["words"])))}
    li = 0
    while li < len(L):
        if li not in lone:
            li += 1
            continue
        r0 = li
        while li + 1 < len(L) and li + 1 in lone:
            li += 1
        r1 = li
        li += 1
        lo_t = None
        if r0 > 0 and L[r0 - 1]["words"]:
            pw = (cand[r0 - 1][0] if r0 - 1 in use else L[r0 - 1]["words"])
            lo_t = pw[-1]["end"]
        hi_t = start(r1 + 1) if r1 + 1 < len(L) and L[r1 + 1]["words"] else None
        a_, b_ = cand[r0][0][0]["start"], cand[r1][0][-1]["end"]
        if (lo_t is None or a_ >= lo_t - 0.05) and (hi_t is None or b_ <= hi_t + 0.05):
            continue
        o0, o1 = L[r0]["words"][0]["start"], L[r1]["words"][-1]["end"]
        g0 = lo_t if lo_t is not None else a_
        g1 = hi_t if hi_t is not None else b_
        if g1 <= g0 or o1 <= o0:
            for k_ in range(r0, r1 + 1):
                use.discard(k_)
            continue
        f_ = lambda t: round(g0 + (t - o0) * (g1 - g0) / (o1 - o0), 3)
        for k_ in range(r0, r1 + 1):
            cand[k_] = ([dict(w, start=f_(w["start"]), end=f_(w["end"])) for w in L[k_]["words"]], 0.0)
    # the last line never moves more than 3 s later (an LRC of a longer version has rows the video doesn't have)
    last = max((li for li in range(len(L)) if L[li]["words"]), default=None)
    if last in use and cand[last][0][0]["start"] - L[last]["words"][0]["start"] > 3.0:
        use.discard(last)
    out = [dict(l, words=cand[li][0], start=cand[li][0][0]["start"], end=cand[li][0][-1]["end"]) if li in use else l
           for li, l in enumerate(L)]
    n_fix = len(use)
    if n_fix:
        print(f"  LRC word times: {n_fix} line(s) the timing AI got wrong timed from the LRC instead "
              f"(video {off:+.1f} s from the LRC)")
    return out, n_fix


def lrc_times_for(lines):
    """The LRC time of each of these lines, or None for a line that has none: the LRC's own rows keep their
    time; a row split into screen lines gives its time to the first part only; a row put in again (a
    repeat filled in) takes the time of the same row's next unused LRC time. None when they don't fit."""
    if not LRC_TIMES:
        return None
    rows = list(LRC_TIMES)
    out, k, rest = [], 0, ""
    norm = lambda s: re.sub(r"\s+", " ", s).strip()
    for l in lines:
        nl = norm(l)
        if rest and rest.startswith(nl):                  # the next part of a row split for the screen
            out.append(None)
            rest = norm(rest[len(nl):])
            continue
        rest = ""
        j = next((j for j in range(k, min(len(rows), k + 4)) if norm(rows[j][0]).startswith(nl)), None)
        if j is None:
            out.append(None)
            continue
        out.append(rows[j][1])
        rest = norm(norm(rows[j][0])[len(nl):])
        k = j + 1
    return out if sum(1 for t in out if t is not None) >= max(4, 0.5 * len(lines)) else None
STAR = os.environ.get("RACE_STAR", "1") == "1"   # alignment with room for singing not in the lyrics


def romanize(core, vocab):
    from unidecode import unidecode
    if HAN_RE.search(core) and not JAPANESE:
        from pypinyin import lazy_pinyin, Style
        r = "".join(lazy_pinyin(core, style=Style.NORMAL, errors=lambda x: unidecode(x)))
    else:
        r = unidecode(core)
    r = r.lower().replace("’", "'")
    r = "".join(c for c in r if c in vocab).strip("'")
    if os.environ.get("RACE_ENFIX", "1") == "1" and core.replace("’", "'").isascii():
        if ENGLISH and os.environ.get("RACE_ENWORDS", "1") == "1":
            # every English word by its sound (tested on DERIK FEIN, CALUM SCOTT, AYRA STARR: word starts within
            # 0.1 s 81.9 % -> 85.1 %, within 0.3 s 95.6 % -> 96.6 %)
            r = sung_spelling(r)
        elif ENGLISH_MIX and (r in _SUNG or r.replace("'", "") in _SUNG):
            # the English in a K-pop / J-pop song: only the dictionary words ("you" = yu, "the" = da), not the
            # sound rules, which also reshaped chants ("Dee da da dee", "Pop off flipsy") and lost those rows
            r = _SUNG.get(r) or _SUNG.get(r.replace("'", "")) or r
        elif r.replace("'", "") in ("i", "im", "id", "ive") or r == "i'll":
            r = _SUNG.get(r) or _SUNG.get(r.replace("'", "")) or r      # "I" sung "ai" (tested: on)
        elif len(r) > 2 and r[:2] in ("kn", "wr"):
            r = r[1:]                              # silent k / w (tested with the "I" fix)
    return r


ENGLISH = False           # set by align() for English songs
ENGLISH_MIX = False       # set by align(): English words inside a Korean / Japanese / Chinese song


# English words matched by how they are SUNG, not spelled: "I" is sung "ai" — matched as the letter i the AI
# waited for the "ee" at the end of it, so "I" / "I'm" started 0.3-0.5 s late in more than half the cases
# (DERIK FEIN - SUN: 12 times; 16 hand-timed songs: "i" 54 %, "im" 58 % off by more than 0.1 s). A silent
# letter (know, write) made the AI leave room for it, so those words started early.
_SUNG = {"i": "ai", "im": "aim", "i'm": "aim", "id": "aid", "i'd": "aid", "ill": None, "i'll": "ail",
         "ive": "aiv", "i've": "aiv"}


# the most common English lyric words, spelled as they sound (the matching AI knows letters by their sound in
# languages written as spoken, like Malay — English spelling misled it: Malay songs 88-98 % of word starts within
# 0.1 s, English 72-87 %)
_SUNG_WORDS = """you=yu your=yor you're=yor youre=yor yours=yorz the=da a=a and=en all=ol we=wi me=mi be=bi he=hi she=shi
know=no knew=nyu known=non to=tu do=du who=hu two=tu too=tu into=intu one=wan once=wans love=lav loved=lavd
lover=laver above=abav of=ov from=fram was=woz what=wot want=wont come=kam some=sam done=dan none=nan
night=nait light=lait right=rait tight=tait might=mait fight=fait sight=sait high=hai sky=skai fly=flai
my=mai by=bai why=wai cry=krai try=trai die=dai lie=lai eye=ai eyes=aiz time=taim mine=main life=laif
like=laik baby=beibi say=sei said=sed again=agen are=ar there=der their=der they=dei where=wer were=wer
here=hir heart=hart would=wud could=kud should=shud good=gud look=luk took=tuk now=nau how=hau down=daun
out=aut about=abaut our=aur hour=aur world=werld word=werd work=werk girl=gerl first=ferst
oh=o ooh=u yeah=ye no=no go=go so=so don't=dont dont=dont won't=wont wont=wont can't=kent cant=kent
it's=its that's=dets thats=dets this=dis these=diz those=doz then=den them=dem than=den though=do through=tru
thought=tot think=tink thing=ting things=tingz nothing=nating something=samting everything=evriting
anything=eniting every=evri ever=ever never=never feel=fil see=si need=nid free=fri tree=tri
just=jast got=got get=get gonna=gana wanna=wana gotta=gata tonight=tunait forever=forever
alone=alon home=hom hold=hold old=old cold=kold gold=gold soul=sol own=on show=sho slow=slo
blue=blu true=tru new=nyu few=fyu through=tru hurt=hert sure=shur pure=pyur breathe=brid breath=bret
other=ader mother=mader brother=brader together=tugeder""".split()
for _w in _SUNG_WORDS:
    _k, _v = _w.split("=")
    _SUNG.setdefault(_k, _v)


def sung_spelling(r):
    k = r.replace("'", "")
    if r in _SUNG and _SUNG[r]:
        return _SUNG[r]
    if k in _SUNG and _SUNG[k]:
        return _SUNG[k]
    if os.environ.get("RACE_ENRULES", "1") == "1" and len(k) > 2:
        k0 = k
        # a few safe sound rules for the other words
        k = re.sub(r"igh", "ai", k)
        k = k.replace("ph", "f").replace("ck", "k").replace("tion", "shon").replace("wh", "w")
        k = re.sub(r"^kn", "n", k)
        k = re.sub(r"^wr", "r", k)
        k = re.sub(r"^th", "d", k) if k0.startswith("th") else k
        k = re.sub(r"ee|ea", "i", k)
        k = re.sub(r"oo", "u", k)
        k = re.sub(r"([^aeiou])e$", r"\1", k) if len(k) > 3 else k   # silent final e (make, love, time)
        return k
    if len(r) > 2 and r[:2] in ("kn", "wr"):
        return r[1:]
    return r


def _japanese_units(line):
    """Japanese: split by reading groups (pykakasi) so kanji get Japanese, not Chinese, sounds."""
    import pykakasi
    units, pending = [], ""
    for seg in pykakasi.kakasi().convert(line):
        o = seg["orig"]
        if has_words(o):
            units.append({"disp": pending + o, "core": o, "reading": seg.get("hepburn") or o})
            pending = ""
        elif units:
            units[-1]["disp"] += o
        else:
            pending += o
    return units


_ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen " \
        "seventeen eighteen nineteen".split()
_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def number_words(n):
    """20 -> 'twenty', 1999 -> 'nineteen ninety nine' (as sung), 365 -> 'three hundred sixty five'."""
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + ("" if n % 10 == 0 else " " + _ONES[n % 10])
    if 1100 <= n <= 2099 and n % 100 and n // 100 != 20:            # years: 1999 nineteen ninety nine
        return number_words(n // 100) + " " + number_words(n % 100)
    if n < 1000:
        return _ONES[n // 100] + " hundred" + ("" if n % 100 == 0 else " " + number_words(n % 100))
    if n < 1000000:
        return number_words(n // 1000) + " thousand" + ("" if n % 1000 == 0 else " " + number_words(n % 1000))
    return " ".join(_ONES[int(c)] for c in str(n))


def number_reading(core, line):
    """How a number written in digits is sung, for the timing only (the screen keeps the digits):
    English words, or Chinese numerals in a Chinese line. None when it is not a plain number."""
    m = re.fullmatch(r"(\d{1,7})(s|th|st|nd|rd)?", core.strip().lower())
    if not m:
        return None
    n = int(m.group(1))
    if HAN_RE.search(line) and not JAPANESE:
        digits = "零一二三四五六七八九"
        if n < 10:
            return digits[n]
        if n < 100:
            return ("" if n // 10 == 1 else digits[n // 10]) + "十" + ("" if n % 10 == 0 else digits[n % 10])
        return "".join(digits[int(c)] for c in str(n))
    w = number_words(n)
    if m.group(2) == "s":                              # the 90s
        w = w[:-1] + "ies" if w.endswith("y") else w + "s"
    return w


# ---- syllables inside a word, so the wipe follows the voice (Studio, Dec 2026): "gembira" sung gem-bi-raaaa
# is wiped gem, bi, then ra held, not evenly over the whole word (which was still on "gem" during "bi")
_SYL_VOW = set("aeiouáàâäéèêëíìîïóòôöúùûüy")
_SYL_DIGRAPHS = ("ng", "ny", "sy", "kh", "gh", "sh", "ch", "th", "ph", "wh")


def syllable_starts(s):
    """Where each syllable of a word in Latin letters starts (indices into s, lower case): gembira -> [0, 3, 5]
    (gem | bi | ra), dengar -> [0, 2] (de | ngar), love -> [0] (a final silent e is not a syllable)."""
    s = s.lower()
    vow = [c in _SYL_VOW and not (c == "y" and (k == 0 or (k + 1 < len(s) and s[k + 1] in _SYL_VOW)))
           for k, c in enumerate(s)]
    nuclei, k = [], 0
    while k < len(s):
        if vow[k]:
            j = k
            while j < len(s) and vow[j]:
                j += 1
            nuclei.append((k, j))
            k = j
        else:
            k += 1
    # English final silent e (love, time, make): not a syllable of its own
    if len(nuclei) >= 2 and nuclei[-1] == (len(s) - 1, len(s)) and s[-1] == "e" and len(s) > 3 \
            and not vow[len(s) - 2] and s[-2] != "l":
        nuclei.pop()
    if len(nuclei) < 2:
        return [0]
    starts = [0]
    for (a0, a1), (b0, b1) in zip(nuclei, nuclei[1:]):
        cons = s[a1:b0]
        if not cons:
            starts.append(b0)                                  # two vowels apart (se-ra-u)
        elif len(cons) == 1:
            starts.append(b0 - 1)                              # bi | ra
        elif cons[-2:] in _SYL_DIGRAPHS:
            starts.append(b0 - 2)                              # de | ngar
        else:
            starts.append(b0 - 1)                              # gem | bi
    return starts


def syllable_pieces_text(text):
    """A displayed word cut into its syllables, keeping every character (spaces / marks stay on the piece
    beside them): 'gembira ' -> ['gem', 'bi', 'ra ']. [text] when it is one syllable or not Latin letters."""
    letters = [(k, c) for k, c in enumerate(text) if c.isalpha()]
    if len(letters) < 3 or not all(ord(c) < 0x250 for _, c in letters):
        return [text]
    st = syllable_starts("".join(c for _, c in letters))
    if len(st) < 2:
        return [text]
    cuts = [letters[i][0] for i in st[1:]]
    out, prev = [], 0
    for c in cuts:
        out.append(text[prev:c])
        prev = c
    out.append(text[prev:])
    return out


def syllable_fracs(roman, spans, ratio):
    """From the timing AI's letter-by-letter spans of a word: how many seconds after the word's start each
    syllable after the first begins. In seconds, not shares, so a word whose end is held longer later (to
    the next word) gives that extra time to its last syllable, where the note is held. None when the word
    has one syllable or the letters don't match."""
    if not roman or len(spans) != len(roman) or not re.fullmatch(r"[a-z']+", roman):
        return None
    letters = [(k, c) for k, c in enumerate(roman) if c.isalpha()]
    st = syllable_starts("".join(c for _, c in letters))
    if len(st) < 2:
        return None
    a = spans[0].start
    if spans[-1].end - a < 3:
        return None
    return [round((spans[letters[i][0]].start - a) * ratio, 3) for i in st[1:]]


def syllable_pieces(w):
    """[(piece, start, end)] of a timed word whose syllables the timing AI placed (see syllable_fracs), or
    None. The pieces follow the voice: a held last syllable gets the long time."""
    fr = w.get("syloff")
    if not fr or os.environ.get("RACE_SYLLABLES", "1") != "1":
        return None
    pcs = syllable_pieces_text(w["text"])
    if len(pcs) != len(fr) + 1:
        return None
    s, e = w["start"], w["end"]
    b = [s] + [s + o for o in fr] + [e]
    if any(b[k + 1] <= b[k] + 0.02 for k in range(len(b) - 1)):
        return None
    return [(p, b[k], b[k + 1]) for k, p in enumerate(pcs)]


def held_syllable(pcs, min_s=0.6, ratio=2.0):
    """Is one syllable held much longer than the others (a long note: gem-bi-raaaa)?"""
    if not pcs or len(pcs) < 2:
        return False
    d = [e - s for _, s, e in pcs]
    m = max(d)
    rest = (sum(d) - m) / (len(d) - 1)
    return m >= min_s and m >= ratio * max(rest, 0.05)


def fit_held_ends(L, min_cut=0.15):
    """A word whose LAST syllable is a long note (gembi-raaaa): the .kas wipes a word evenly from its start to
    its end, so a long end makes the start late (still on "gem" while "bi" is sung). The start matters more:
    the word ends where an even wipe reaches the last syllable just as it is sung, and the held note is not
    drawn out (the team's rule, Dec 2026). A long note in the middle of a word is left alone (cutting the end
    would make the syllables after it early). Returns (lines, how many words)."""
    n = 0
    out = []
    for l in L:
        ws = []
        for w in l["words"]:
            pcs = syllable_pieces(w)
            if pcs and len(pcs) >= 2:
                d = [e - s for _, s, e in pcs]
                if d[-1] == max(d) and held_syllable(pcs):
                    word = w["text"].rstrip()
                    before = len("".join(p for p, _, _ in pcs[:-1]))
                    frac = before / max(1, len(word))
                    if 0 < frac < 1:
                        new_end = w["start"] + (pcs[-1][1] - w["start"]) / frac
                        new_end = max(new_end, pcs[-1][1] + 0.12)
                        if new_end < w["end"] - min_cut:
                            w = dict(w, end=round(new_end, 3))
                            n += 1
            ws.append(w)
        # the LINE stays on screen for the whole held note (only the word's wipe finishes sooner)
        out.append(dict(l, words=ws))
    return out, n


def split_units(line, vocab):
    """Split a lyric line into alignable units, keeping the original text for display."""
    if JAPANESE and (KANA_RE.search(line) or HAN_RE.search(line)):
        units = _japanese_units(line)
    else:
        units, pos, pending = [], 0, ""
        spans_ = list(token_spans(line))
        if "*" in line and os.environ.get("RACE_MASKED", "1") == "1":
            # censored words ("****", "f**k") are words too: their letters are hidden, the singing is not
            for m_ in re.finditer(r"[\w'’]*\*[\w*'’]*", line):
                a_, b_ = m_.span()
                spans_ = [s_ for s_ in spans_ if s_[1] <= a_ or s_[0] >= b_] + [(a_, b_)]
            spans_.sort()
        for a_, b_ in spans_:
            between = line[pos:a_]
            if units:
                units[-1]["disp"] += between
            else:
                pending += between
            units.append({"disp": pending + line[a_:b_], "core": line[a_:b_]})
            pending, pos = "", b_
        if units:
            units[-1]["disp"] += line[pos:]
    # attach units that can't be spoken (numbers, symbols) to a neighbour
    out, carry = [], ""
    for u in units:
        if "reading" not in u and os.environ.get("RACE_NUMBERS", "1") == "1":
            nr = number_reading(u["core"], line)        # "20" is sung "twenty": give the timing AI the sound
            if nr:
                u["reading"] = nr
        u["roman"] = romanize(u.get("reading", u["core"]), vocab)
        if "*" in u["core"] and re.fullmatch(r"[\w*'’]+", u["core"]) and os.environ.get("RACE_MASKED", "1") == "1":
            # a censored word ("****", "f**k") is still SUNG: it keeps its own place, matched to "anything"
            # (the star) — joined to the word before it, the next words were pulled onto it and came early
            # (ALEX WARREN - YARD SALE "All the **** that I tried to save": "that I" 0.6 s early)
            u["roman"], u["masked"] = "*", True
        if not u["roman"]:
            if out:
                out[-1]["disp"] += u["disp"]
            else:
                carry += u["disp"]
            continue
        u["disp"] = carry + u["disp"]
        carry = ""
        out.append(u)
    if carry and out:
        out[-1]["disp"] += carry
    return out


# ---------------------------------------------------------------- audio
def has_audio(path):
    r = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                        "-of", "csv=p=0", str(path)], env=ENV, capture_output=True, text=True)
    return bool(r.stdout.strip())


def extract_audio(video, work, audio_file=None):
    out = work / "audio.wav"
    src = audio_file or video
    tag = work / "audio_source.txt"
    src = Path(src)
    key = f"{src.name}|{src.stat().st_size}"
    if out.exists() and tag.exists():
        saved = tag.read_text(encoding="utf-8").strip()
        # same audio source, even if the song folder was moved (older versions saved the full path)
        if saved == key or Path(saved).name == src.name:
            if saved != key:
                tag.write_text(key, encoding="utf-8")
            return out
    if not has_audio(src):
        sys.exit("\n✖ This video has no sound in it (it's picture only).\n"
                 "  Look in the same folder for a separate audio file (.m4a, .mp3, .aac, .wav)\n"
                 "  and run again — you'll be asked for it — or use a video that has sound.")
    step("Extracting the audio")
    for f in (work / "htdemucs", work / "alignment.json", work / "emission.npy", work / "emission.json",
              work / "emission_star.npy", work / "emission_star.json"):
        if f.exists():
            shutil.rmtree(f) if f.is_dir() else f.unlink()
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", src, "-vn",
         "-ac", "2", "-ar", "44100", out], "Audio extraction")
    tag.write_text(key, encoding="utf-8")
    return out


_DEVICE = None


def best_device():
    """The NVIDIA graphics card when PyTorch can use it (many times faster), else the processor.

    "Can use" is tried, not assumed: a PyTorch without code for the card (an RTX 50 card with the CUDA 12.1
    build) still says CUDA is available, then fails with "no kernel image is available". RACE_DEVICE=cpu forces
    the processor."""
    global _DEVICE
    if _DEVICE is None:
        _DEVICE = "cpu"
        try:
            import torch
            if os.environ.get("RACE_DEVICE", "") != "cpu" and torch.cuda.is_available():
                if (torch.ones(2, device="cuda") * 2).sum().item() == 4:
                    _DEVICE = "cuda"
        except Exception as ex:
            print(f"(graphics card not usable, using the processor: {str(ex).splitlines()[0]})", flush=True)
    return _DEVICE


def separate(audio, work, device):
    d = work / "htdemucs" / "audio"
    voc, inst = d / "vocals.wav", d / "no_vocals.wav"
    if voc.exists() and inst.exists():
        print("  (using vocals separated earlier)")
        return voc, inst
    step("Separating vocals from music — this is the slow part (a few minutes)")
    run([sys.executable, "-m", "demucs.separate", "--two-stems", "vocals", "-n", "htdemucs",
         "-d", device, "-o", work, audio], "Vocal separation")
    return voc, inst


def get_emission(vocals, work, device, star=None):
    """What the timing AI hears in the singing, frame by frame. Saved, so re-runs and the
    lyrics repair don't have to listen again."""
    import numpy as np
    import torch
    v16 = work / "vocals16k.wav"
    st = Path(vocals).stat()
    key = f"{st.st_size}|{int(st.st_mtime)}"
    star = STAR if star is None else star
    ef, kf = work / ("emission_star.npy" if star else "emission.npy"), work / ("emission_star.json" if star else "emission.json")
    if ef.exists() and kf.exists() and v16.exists():
        try:
            k = json.loads(kf.read_text(encoding="utf-8"))
            if k.get("key") == key:
                return torch.from_numpy(np.load(ef)).unsqueeze(0), k["ratio"]
        except Exception:
            pass
    import soundfile as sf
    import torchaudio
    step("Listening to the singing")
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", vocals, "-ac", "1", "-ar", "16000", v16],
        "Audio conversion")
    data, sr = sf.read(str(v16), dtype="float32")
    if data.ndim > 1:
        data = data.mean(axis=1)
    wav = torch.from_numpy(np.ascontiguousarray(data)).unsqueeze(0)
    N = wav.shape[1]
    model = torchaudio.pipelines.MMS_FA.get_model(with_star=star).to(device).eval()
    # 30 s chunks with context, to keep memory small on long songs
    chunk, ctxs = 30 * sr, 2 * sr
    parts = []
    with torch.inference_mode():
        for s in range(0, N, chunk):
            a, b = max(0, s - ctxs), min(N, s + chunk + ctxs)
            em, _ = model(wav[:, a:b].to(device))
            em = torch.log_softmax(em, dim=-1).cpu()
            fps = em.shape[1] / (b - a)
            i0 = int(round((s - a) * fps))
            i1 = i0 + int(round((min(s + chunk, N) - s) * fps))
            parts.append(em[:, i0:min(i1, em.shape[1])])
            print(f"  listening… {min(s + chunk, N) / sr:5.0f}s / {N / sr:.0f}s", end="\r", flush=True)
    print()
    emission = torch.cat(parts, dim=1)
    ratio = N / emission.shape[1] / sr
    np.save(ef, emission[0].numpy())
    kf.write_text(json.dumps({"key": key, "ratio": ratio}), encoding="utf-8")
    return emission, ratio


def _mel_bank(sr, n_fft, n_mels=40, fmin=80.0, fmax=5000.0):
    import numpy as np
    mel = lambda f: 2595 * np.log10(1 + f / 700.0)
    hz = lambda z: 700 * (10 ** (z / 2595.0) - 1)
    pts = hz(np.linspace(mel(fmin), mel(fmax), n_mels + 2))
    bins = np.floor((n_fft + 1) * pts / sr).astype(int)
    fb = np.zeros((n_mels, n_fft // 2 + 1), dtype=np.float32)
    for i in range(n_mels):
        a, b, c = bins[i], bins[i + 1], bins[i + 2]
        for k in range(a, b):
            fb[i, k] = (k - a) / max(1, b - a)
        for k in range(b, c):
            fb[i, k] = (c - k) / max(1, c - b)
    return fb


class Aligner:
    """Lines up lyric rows with the singing (fast, once the AI has listened)."""

    def __init__(self, emission, ratio):
        import torchaudio
        bundle = torchaudio.pipelines.MMS_FA
        self.vocab = set(bundle.get_dict(star=None).keys()) - {"-"}
        self.tokenizer, self.aligner = bundle.get_tokenizer(), bundle.get_aligner()
        self.em, self.ratio = emission, ratio
        self.units = {}
        # confidence scores as without the "anything else" column, so they mean what the checks expect
        # (with it every score is about half: DEAR GOD showed 24 of 45 rows as "not found")
        self.em_ns = None
        if emission.shape[-1] > 28:
            import torch
            self.em_ns = torch.log_softmax(emission[..., :28], dim=-1)

    def span_score(self, sp, f0=0):
        if self.em_ns is None:
            return float(sum(s.score for s in sp) / len(sp))
        import torch
        sc = []
        for s in sp:
            if s.token >= self.em_ns.shape[2]:              # the star (a censored word): its own score
                sc.append(float(torch.exp(torch.tensor(s.score))) if s.score <= 0 else float(s.score))
                continue
            seg = self.em_ns[0, f0 + s.start:f0 + max(s.end, s.start + 1), s.token]
            sc.append(float(torch.exp(seg).mean()))
        return sum(sc) / len(sc)

    def split(self, line):
        if line not in self.units:
            self.units[line] = split_units(line, self.vocab)
        return self.units[line]

    def rows(self, lines):
        res = self.rows_checked(lines)
        if getattr(self, "heard", None) and os.environ.get("RACE_SPLITCHECK", "1") == "1":
            try:
                sp = self.split_check(lines, res)
                if sp:
                    sub, owner = sp
                    r2 = self.rows_checked(sub)
                    merged = {}
                    for r in r2:
                        o = owner[r["row"]]
                        m = merged.setdefault(o, {"text": lines[o], "words": [], "row": o})
                        if m["words"] and r["words"]:
                            # the cut dropped the space between the two parts ("go hide" came out "gohide")
                            built = "".join(w["text"] for w in m["words"])
                            if lines[o][len(built):len(built) + 1] == " " and not built.endswith(" "):
                                m["words"][-1]["text"] += " "
                        m["words"] += r["words"]
                    # a split that tears one sung line apart is undone for that line (DERIK FEIN - SUN: "I" stayed at
                    # 2:11, "just want a little sun" jumped 7 s on to the next repeat)
                    before = {r["row"]: r for r in res}
                    for o, m in merged.items():
                        W_ = m["words"]
                        gaps_ = [W_[j + 1]["start"] - W_[j]["end"] for j in range(len(W_) - 1)]
                        if gaps_ and max(gaps_) > 2.5 and o in before:
                            W0 = before[o]["words"]
                            g0 = [W0[j + 1]["start"] - W0[j]["end"] for j in range(len(W0) - 1)]
                            if not g0 or max(g0) < max(gaps_):
                                merged[o] = before[o]
                    res = [merged[o] for o in sorted(merged)]
            except ValueError:
                raise
            except Exception as ex:
                print(f"  (word check skipped: {ex})")
        return res

    def rows_checked(self, lines):
        res = self.align_window(lines)
        if getattr(self, "heard", None):
            try:
                # a few rounds: each round's better timing lets the next round tie repeats (a chorus line
                # sung every 6 s) to the right one
                for _ in range(4):
                    new = self.anchor_fix(lines, res)
                    if new is res:
                        break
                    res = new
            except ValueError:
                raise
            except Exception as ex:                    # never lose the plain result over a check
                print(f"  (listening check skipped: {ex})")
        T_ = lrc_times_for(lines) if LRC_TIMES and os.environ.get("RACE_LRC", "1") == "1" else None
        if T_:
            try:
                res = self.lrc_fix(lines, res, T_)
            except ValueError:
                raise
            except Exception as ex:
                print(f"  (LRC time check skipped: {ex})")
        if getattr(self, "heard", None):
            if os.environ.get("RACE_ENDCHECK", "1") == "1":
                try:
                    res = self.row_end_fix(lines, res)
                except ValueError:
                    raise
                except Exception as ex:
                    print(f"  (line-end check skipped: {ex})")
        return res

    lrc_notes = []                                     # [(LRC time, row, where it is sung)] where they disagree

    def _heard_share(self, text, a, b):
        """How much of a row the listening AI heard between a and b (0-1), or None without it."""
        from difflib import SequenceMatcher
        H = getattr(self, "heard", None)
        keys = anchor_keys(text)
        if not H or not keys:
            return None
        hk = [k for h in H if a - 0.5 <= h[1] <= b + 0.5 for k in anchor_keys(h[0])]
        sm = SequenceMatcher(None, keys, hk, autojunk=False)
        return sum(m.size for m in sm.get_matching_blocks()) / len(keys)

    def _lrc_better(self, text, old, new):
        """Is the row placed by its LRC time (new) at least as good as where the matching put it (old)?"""
        sc = lambda r: sum(w.get("score", 0) for w in r["words"]) / max(1, len(r["words"]))
        if sc(new) < sc(old) - 0.05:
            return False
        h_old = self._heard_share(text, old["words"][0]["start"], old["words"][-1]["end"])
        h_new = self._heard_share(text, new["words"][0]["start"], new["words"][-1]["end"])
        if h_old is not None and h_new is not None and h_new < h_old:
            return False
        return True

    def lrc_fix(self, lines, res, T):
        """The lyrics came from an LRC, which says when each row is sung (Studio, Dec 2026). First the
        shift between the LRC and this video is found (the median difference: an MV often has a longer
        intro than the audio the LRC was timed to). A row more than RACE_LRC_S (1.5 s) from its LRC time
        (+ shift) is matched again inside its own LRC time window (DIIV - DARE ME: the outro "Who might"
        repeats had been squeezed 10-25 s early). An LRC that does not fit this video is not used."""
        import statistics
        starts = {r["row"]: r["words"][0]["start"] for r in res if r.get("words")}
        diffs = [starts[ri] - T[ri] for ri in starts if T[ri] is not None]
        if len(diffs) < 4:
            return res
        off = statistics.median(diffs)
        fit = sum(1 for d in diffs if abs(d - off) <= 1.0) / len(diffs)
        if fit < 0.4:
            if not getattr(self, "_lrc_told", False):
                print(f"  LRC times don't fit this video (only {fit:.0%} of rows near them) — not used")
                self._lrc_told = True
            return res
        lim = float(os.environ.get("RACE_LRC_S", "1.5"))
        n = len(lines)
        # rows without an LRC time of their own (the 2nd part of a row split for the screen) are not judged
        bad = {ri for ri in range(n) if T[ri] is not None and (ri not in starts or abs(starts[ri] - (T[ri] + off)) > lim)}
        # the window of a bad row runs to the next row that has an LRC time
        nxt_t = [None] * n
        later = None
        for ri in range(n - 1, -1, -1):
            nxt_t[ri] = later
            if T[ri] is not None:
                later = T[ri]
        if not bad:
            return res
        by = {r["row"]: r for r in res}
        end = self.em.shape[1] * self.ratio
        out, fixed = [], 0
        for ri in range(n):
            if ri not in bad:
                if ri in by:
                    out.append(by[ri])
                continue
            prev_end = out[-1]["words"][-1]["end"] if out and out[-1]["words"] else 0.0
            t0 = max(prev_end, T[ri] + off - 0.8)
            # up to the next row's LRC time; never past the next row that is already right
            nxt = next((j for j in range(ri + 1, n) if j not in bad and j in starts), None)
            t1 = nxt_t[ri] + off - 0.05 if nxt_t[ri] is not None else min(end, T[ri] + off + 10.0)
            if nxt is not None and nxt == ri + 1:
                t1 = min(t1, starts[nxt] - 0.05)
            t1 = min(t1, end)
            part = []
            if t1 - t0 > 0.3:
                try:
                    part = self.align_window([lines[ri]], t0, t1)
                except Exception:
                    part = []
            # the LRC is only a guide: the move is kept only when the singing agrees with it (the timing AI is
            # at least as sure there, and the listening AI heard at least as many of the row's words there);
            # otherwise the row stays where it is sung and the LRC time is reported as doubtful
            if part and part[0]["words"]:
                part[0]["row"] = ri
                old = by.get(ri)
                if old is None or self._lrc_better(lines[ri], old, part[0]):
                    out.append(part[0])
                    fixed += 1
                else:
                    out.append(old)
                    note = (T[ri] + off, lines[ri], old["words"][0]["start"])
                    if note[1] not in {n_[1] for n_ in self.lrc_notes if abs(n_[0] - note[0]) < 0.5}:
                        self.lrc_notes.append(note)
            elif ri in by:
                out.append(by[ri])
        if fixed and not getattr(self, "_lrc_said", False):
            print(f"  LRC times: video is {off:+.1f} s from the LRC; {fixed} row(s) more than {lim:g} s from their "
                  f"LRC time matched again there")
            self._lrc_said = True
        return out

    def row_end_fix(self, lines, res):
        """Second opinion on where each row ENDS (SongHub Studio, Dec 2026). The start check above only
        looks at where a row begins; inside a row the matching can stretch a misheard part and push the rest
        late (ADÉLA - RED BOTTOMS: "wear me out" heard as "worry about", so "too many times, too many times"
        came 2 s late although the row started right). When the listening AI clearly heard the row's last
        words and the row ends more than RACE_END_S (0.5 s) away from there, the row is matched again inside
        [its start, where its last word was heard]."""
        from difflib import SequenceMatcher
        H = self.heard
        if not H:
            return res
        lim = float(os.environ.get("RACE_END_S", "0.5"))
        hkeys = []                                       # (key, heard index)
        for hi, h in enumerate(H):
            for k in anchor_keys(h[0]):
                hkeys.append((k, hi))
        hstart = [H[hi][1] for _, hi in hkeys]
        import bisect
        out, fixed = [], 0
        for r in res:
            ri = r["row"]
            line = lines[ri]
            keys = anchor_keys(line)
            units = self.split(line)
            W = r["words"]
            if len(keys) < 3 or not (len(keys) == len(units) == len(W)):
                out.append(r)
                continue
            # what was heard around this row, paired with its words IN ORDER (a phrase sung twice in one row
            # pairs first with first, second with second)
            a = bisect.bisect_left(hstart, W[0]["start"] - 2.5)
            b = bisect.bisect_right(hstart, W[-1]["end"] + 2.5)
            win = hkeys[a:b]
            sm = SequenceMatcher(None, keys, [k for k, _ in win], autojunk=False)
            anchors = []                                 # (word index, heard start) of strong runs
            # 2-word runs (RACE_PAIR_P=0.8) were tried on DIIV / ADÉLA / THE STROKES: slightly worse, so off
            min2 = float(os.environ.get("RACE_PAIR_P", "9"))
            for blk in sm.get_matching_blocks():
                if blk.size < 2:
                    continue
                hs = [H[win[blk.b + j][1]] for j in range(blk.size)]
                p_ = sum(float(h[3]) if len(h) > 3 else 1.0 for h in hs) / blk.size
                if p_ < 0.5 or (blk.size == 2 and p_ < min2):
                    continue
                off = [abs(W[blk.a + j]["start"] - hs[j][1]) for j in range(blk.size)]
                anchors.append((blk.a, hs[0][1], hs[-1][2], sorted(off)[len(off) // 2], blk.a + blk.size))
            bad = [x for x in anchors if x[3] > lim]
            if not bad:
                out.append(r)
                continue
            # cut the row at each strong heard run and match the pieces inside their heard time
            cuts = sorted({x[0] for x in anchors if x[0] > 0})
            bounds = [0] + cuts + [len(units)]
            start_at = {x[0]: x[1] for x in anchors}
            end_at = {x[4]: x[2] for x in anchors}
            prev_end = out[-1]["words"][-1]["end"] if out and out[-1]["words"] else 0.0
            words, ok = [], True
            for x, y in zip(bounds, bounds[1:]):
                txt = "".join(u["disp"] for u in units[x:y]).strip()
                t0 = max(prev_end, (start_at[x] - 0.15) if x in start_at else (W[x]["start"] - 0.05 if x == 0 else prev_end))
                t1 = (end_at[y] + 0.3) if y in end_at else (start_at[y] - 0.05 if y in start_at else W[-1]["end"] + 0.5)
                if not txt or t1 - t0 < 0.12 * (y - x):
                    ok = False
                    break
                try:
                    part = self.align_window([txt], t0, t1)
                except Exception:
                    part = []
                if not part or len(part[0]["words"]) != y - x:
                    ok = False
                    break
                words += part[0]["words"]
                prev_end = part[0]["words"][-1]["end"]
            if ok and len(words) == len(W):
                for w_new, w_old in zip(words, W):
                    w_new["text"] = w_old["text"]        # keep the row's own spacing / spelling
                out.append({**r, "words": words})
                fixed += 1
            else:
                out.append(r)
        if fixed:
            print(f"  Word check: {fixed} row(s) had heard words more than {lim:g} s away inside the row — matched again in pieces")
        return out

    def heard_hits(self, lines, res):
        """Which lyric keys the listening AI clearly heard, and when: (flat keys [(key, row)], {flat index:
        heard index}), only runs of 3+ keys in a row, each paired with the nearest place it fits."""
        H = self.heard
        flat = [(k, ri) for ri, l in enumerate(lines) for k in anchor_keys(l)]
        if len(flat) < 6:
            return flat, {}
        # where the first matching put each key (spread over its row): a heard key is paired with the
        # NEAREST place it fits, so a chorus heard 3 times is not tied to the wrong repeat, and a part the
        # listening AI missed does not drag later rows along
        span = {r["row"]: (r["words"][0]["start"], r["words"][-1]["end"]) for r in res}
        cnt = {}
        for _, ri in flat:
            cnt[ri] = cnt.get(ri, 0) + 1
        seen, old_t = {}, []
        for _, ri in flat:
            k = seen.get(ri, 0)
            seen[ri] = k + 1
            a_, b_ = span.get(ri, (None, None))
            if a_ is None:
                old_t.append(old_t[-1] if old_t else 0.0)
            else:
                old_t.append(a_ + (b_ - a_) * k / cnt[ri])
        pairs = match_near_fast(flat, old_t, H, scale=float(os.environ.get("RACE_ASCALE", "40")),
                                 max_shift=float(os.environ.get("RACE_AMAX", "60")))
        # tested: 30 > 16 (SYASYA, LIE); 60 = 30 on 10 songs and fixes DOLLA - UGLY (its last rows had been
        # dragged 45 s late, past the spoken outro, out of reach of 30)
        hit, run = {}, []
        for x, y in pairs + [(None, None)]:          # keep only runs of 3+ keys in a row
            if run and x is not None and (x, y) == (run[-1][0] + 1, run[-1][1] + 1):
                run.append((x, y))
                continue
            if len(run) >= int(os.environ.get("RACE_ARUN", "3")):
                hit.update(dict(run))
            run = [(x, y)] if x is not None else []
        return flat, hit

    def split_check(self, lines, res):
        """Word-level second opinion: a word the listening AI clearly heard more than 1.2 s from where the
        matching put it (inside a row whose start is fine — Lana Del Rey "…will spend | her life alone",
        5 s off) splits its row there, so each part can be matched again on its own.
        Returns (sub-rows, owner row of each) or None."""
        H = self.heard
        flat, hit = self.heard_hits(lines, res)
        if not hit:
            return None
        by_row = {r["row"]: r for r in res}
        sub, owner, k0, cut_any = [], [], 0, False
        for ri, l in enumerate(lines):
            keys = anchor_keys(l)
            idx = list(range(k0, k0 + len(keys)))
            k0 += len(keys)
            units = self.split(l)
            r = by_row.get(ri)
            cuts = []
            if os.environ.get("RACE_SPLITDBG") == "1" and r and len(units) >= 2:
                print(f"  [split] row {ri} units {len(units)} keys {len(keys)} words {len(r['words'])} "
                      f"hits {sum(1 for i in idx if i in hit)}  {l[:40]}")
            if r and len(units) == len(keys) == len(r["words"]) and len(units) >= 2:
                for j, i in enumerate(idx):
                    if j and i in hit and abs(r["words"][j]["start"] - H[hit[i]][1]) > 1.2:
                        prev_bad = idx[j - 1] in hit and abs(r["words"][j - 1]["start"] - H[hit[idx[j - 1]]][1]) > 1.2
                        if not prev_bad:
                            cuts.append(j)
            if not cuts:
                sub.append(l)
                owner.append(ri)
                continue
            cut_any = True
            b = [0] + cuts + [len(units)]
            for x, y in zip(b, b[1:]):
                txt = "".join(u["disp"] for u in units[x:y]).strip()
                if txt:
                    sub.append(txt)
                    owner.append(ri)
        return (sub, owner) if cut_any else None

    def anchor_fix(self, lines, res):
        """Second opinion from the listening AI: rows it clearly heard ("anchors") must start near where it
        heard them. If the matching drifted (a stuck chorus pushing everything 5-12 s late), match the
        lyrics again in pieces, each piece starting at an anchor, so one mistake cannot spread."""
        H = self.heard
        flat, hit = self.heard_hits(lines, res)
        if not hit:
            return res
        by_row = {}
        for i, (_, ri) in enumerate(flat):
            by_row.setdefault(ri, []).append(i)
        anchors, last = {}, -1.0
        for ri in sorted(by_row):
            idx = by_row[ri]
            m = [i for i in idx if i in hit]
            # half the row heard is enough (was 60 %: KIIIKIII "우리끼리 또 Crazy" heard "우리 끼니 또 crazy" stayed
            # unanchored and 6 rows came out scrambled; Korean 81.8 -> 83.8 % on its own, no language lost)
            if len(idx) < 2 or len(m) < max(2, float(os.environ.get("RACE_AFRAC", "0.5")) * len(idx)):
                continue
            if len({flat[i][0] for i in idx}) < 3:
                # one sound over and over ("La la la la", "big big big"): heard anywhere, it says nothing about
                # where this row is (樱花草: the La-la rows were tied to la-las 12-24 s later, the last chorus drifted)
                continue
            first = idx[0] if idx[0] in hit else (idx[1] if idx[1] in hit else None)
            if first is None:
                continue
            t0 = H[hit[first]][1] - (0.25 if first != idx[0] else 0.0)
            t1 = H[hit[max(m)]][2]
            if t0 > last + 0.2:                        # keep them in order
                anchors[ri] = (t0, t1)
                last = t0
        if not anchors:
            return res
        # (not for Malay: what the listening AI hears in Malay is too unsure to carry anywhere — HARRA, ERNIE ZAKRI
        # lost rows with it)
        if os.environ.get("RACE_XFER", "1") == "1" and getattr(self, "work", None) \
                and getattr(self, "lang", None) not in ("ms", "id"):
            try:                                       # a chorus heard once: the same music elsewhere
                anchors = self.transfer_anchors(lines, res, anchors)
            except Exception as ex:
                print(f"  (repeat anchors skipped: {ex})")
        start_of = {r["row"]: r["words"][0]["start"] for r in res}
        # a row more than RACE_ANCHOR_S seconds from where the listening AI heard it: match again around it
        lim = float(os.environ.get("RACE_ANCHOR_S", "1.0"))
        bad = [ri for ri, (t0, _) in anchors.items() if ri in start_of and abs(start_of[ri] - t0) > lim]
        if not bad:
            return res
        cuts = sorted(set([0] + list(anchors)))
        end = self.em.shape[1] * self.ratio
        out = []
        old = {r["row"]: r for r in res}
        for bi, s in enumerate(cuts):
            e = cuts[bi + 1] if bi + 1 < len(cuts) else len(lines)
            t0 = max(0.0, anchors[s][0] - 0.6) if s in anchors else 0.0
            if out and out[-1]["words"]:
                # never before the previous line has finished (新年恭喜你: "天天…" began under "…你")
                t0 = max(t0, out[-1]["words"][-1]["end"])
            t1 = anchors[e][0] - 0.05 if e in anchors else end
            if e not in anchors and s in anchors and os.environ.get("RACE_LASTCAP", "1") == "1":
                # the last rows after the last heard row: not anywhere up to the end of the video (DOLLA -
                # UGLY: "Yeah it's gonna get" heard at 2:53, matched to the spoken outro at 2:59)
                t1 = min(t1, anchors[s][1] + 1.5 + 6.0 * (e - s - 1))
            if os.environ.get("RACE_ANCDBG") == "1" and e - s <= 3:
                print(f"  [anchor] rows {s}-{e - 1} window {t0:.1f}-{t1:.1f}  {lines[s][:30]}")
            try:
                part = self.align_window(lines[s:e], t0, t1)
                for r in part:
                    r["row"] += s
                out += part
            except Exception:
                out += [old[ri] for ri in range(s, e) if ri in old]
        if not getattr(self, "_told", False):
            print(f"  Listening check: {len(bad)} row(s) were off by more than {lim:g} s — matched again around them")
            self._told = True
        return out

    # ---- a chorus heard in one place, unheard in another: the listening AI's times carried over by the music
    def _music(self):
        """Sound fingerprint of the vocals, 10 ms frames (unit vectors of normalised log-mel; silence = 0)."""
        if getattr(self, "_mus", None) is None:
            import wave
            import numpy as np
            with wave.open(str(Path(self.work) / "vocals16k.wav")) as w:
                sr = w.getframerate()
                x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
            hop, n_fft, n_mels = sr // 100, 1024, 40
            n = 1 + (len(x) - n_fft) // hop
            M = np.empty((n, n_mels), dtype=np.float32)
            db = np.empty(n, dtype=np.float32)
            fb = _mel_bank(sr, n_fft, n_mels)
            win = np.hanning(n_fft).astype(np.float32)
            for a in range(0, n, 2000):                       # in pieces: little memory on long songs
                b = min(n, a + 2000)
                idx = np.arange(n_fft)[None, :] + hop * np.arange(a, b)[:, None]
                P = np.abs(np.fft.rfft(x[idx] * win[None, :], axis=1)) ** 2
                M[a:b] = np.log10(P @ fb.T + 1e-8)
                db[a:b] = 10 * np.log10(P.sum(1) + 1e-10)
            db -= np.percentile(db, 99)
            Z = (M - M.mean(0)) / (M.std(0) + 1e-6)
            U = Z / (np.linalg.norm(Z, axis=1, keepdims=True) + 1e-6)
            U[db < -35] = 0.0
            self._mus = U
        return self._mus

    def _music_lag(self, a0, a1, want, reach=12.0):
        """Seconds from the sound at a0..a1 to where the same sound comes again near `want` seconds later:
        (lag, match, best match elsewhere) or None."""
        import numpy as np
        U = self._music()
        f0, f1 = max(0, int(a0 * 100)), min(len(U), int(a1 * 100))
        A = U[f0:f1]
        w = int((np.abs(A).sum(1) > 0).sum())
        if w < 80:
            return None
        lo = max(int((want - reach) * 100), f1 - f0)        # after it, not overlapping
        hi = min(int((want + reach) * 100), len(U) - f1)
        if hi <= lo:
            return None
        lags = np.arange(lo, hi + 1)
        sc = np.array([float((A * U[f0 + g:f1 + g]).sum()) / w for g in lags])
        pen = sc - 0.004 * np.abs(lags / 100.0 - want)        # the nearer of two equal matches
        k = int(np.argmax(pen))
        far = np.abs(lags - lags[k]) > 100
        return lags[k] / 100.0, float(sc[k]), (float(sc[far].max()) if far.any() else -1.0)

    def transfer_anchors(self, lines, res, anchors):
        """Rows sung again (the same text in the same order, a chorus) where the listening AI heard them in one
        place but not in another get an anchor there too: where the same music comes again. Matching then
        cannot drift through the unheard chorus (aespa / BIGBANG / KISS OF LIFE: 5-10 rows seconds late)."""
        norm_ = [re.sub(r"[\W_]+", "", l.lower()) for l in lines]
        cur = {r["row"]: (r["words"][0]["start"], r["words"][-1]["end"]) for r in res if r["words"]}
        n = len(lines)
        new = dict(anchors)
        for b in range(n):
            if b in new or b not in cur or not norm_[b]:
                continue
            best = None
            for a in sorted(anchors):
                if a == b or norm_[a] != norm_[b]:
                    continue
                # a row repeated within a few rows ("Everything big / big big big / ... / Everything big"):
                # which repeat the listening AI heard is a guess, so its time is not carried anywhere
                if any(norm_[x] == norm_[a] for x in range(max(0, a - 4), min(n, a + 5)) if x != a):
                    continue
                # the run of equal rows around a / b (at least 2 rows, or one long row)
                lo_ = 0
                while a - lo_ - 1 >= 0 and b - lo_ - 1 >= 0 and a - lo_ - 1 != b and b - lo_ - 1 != a \
                        and norm_[a - lo_ - 1] == norm_[b - lo_ - 1] and norm_[a - lo_ - 1]:
                    lo_ += 1
                hi_ = 0
                while a + hi_ + 1 < n and b + hi_ + 1 < n and a + hi_ + 1 != b and b + hi_ + 1 != a \
                        and norm_[a + hi_ + 1] == norm_[b + hi_ + 1] and norm_[a + hi_ + 1]:
                    hi_ += 1
                k = lo_ + hi_ + 1
                if k < 3:
                    continue
                if best is None or k > best[1]:
                    best = (a, k, lo_, hi_)
            if best is None:
                continue
            a, k, lo_, hi_ = best
            ra, rb = list(range(a - lo_, a + hi_ + 1)), list(range(b - lo_, b + hi_ + 1))
            if not all(r in cur for r in ra + rb):
                continue
            t_a0 = min(anchors[r][0] if r in anchors else cur[r][0] for r in ra)
            t_a1 = max(anchors[r][1] if r in anchors else cur[r][1] for r in ra)
            if t_a1 - t_a0 < 4.0:
                continue                                    # too short to be told apart from other music
            sign = 1 if b > a else -1
            want = cur[b][0] - anchors[a][0]
            ck = (ra[0], ra[-1], rb[0], rb[-1])
            cache = self.__dict__.setdefault("_lag_cache", {})
            if ck in cache:
                r_ = cache[ck]
            elif sign > 0:
                r_ = self._music_lag(t_a0 - 0.2, t_a1 + 0.2, want)
            else:                                            # the heard one is the later: match backwards
                t_b0 = min(cur[r][0] for r in rb)
                t_b1 = max(cur[r][1] for r in rb)
                r_ = self._music_lag(t_b0 - 0.2, t_b1 + 0.2, -want)
                r_ = (-r_[0], r_[1], r_[2]) if r_ else None
            cache[ck] = r_
            if not r_:
                continue
            lag, sc, ru = r_
            if sc < 0.5 or sc - ru < 0.1:
                continue
            t0, t1 = anchors[a][0] + lag, anchors[a][1] + lag
            # in order with the anchors around it
            before = [new[r][0] for r in new if r < b]
            after = [new[r][0] for r in new if r > b]
            if (before and t0 <= max(before) + 0.2) or (after and t0 >= min(after) - 0.2):
                continue
            new[b] = (t0, t1)
            if os.environ.get("RACE_ANCDBG") == "1":
                print(f"  [repeat anchor] row {b} at {t0:.2f} (from row {a}, {k} rows, match {sc:.2f}/{ru:.2f})  {lines[b][:30]}")
        added = len(new) - len(anchors)
        if added and not getattr(self, "_told_x", False):
            print(f"  Chorus check: {added} sung-again row(s) placed by the music of where they were heard")
            self._told_x = True
        return dict(sorted(new.items()))

    def align_window(self, lines, t0=0.0, t1=None):
        import torch
        f0 = int(max(0.0, t0) / self.ratio)
        f1 = self.em.shape[1] if t1 is None else min(self.em.shape[1], int(t1 / self.ratio) + 1)
        em = self.em[:, f0:f1]
        off = f0 * self.ratio
        per_line = [self.split(l) for l in lines]
        words, index = [], []
        star = self.em.shape[-1] > 28                # emission has the "anything else" (star) column
        for li, us in enumerate(per_line):
            if star and us:
                # between lyric rows: room for singing that is not in the lyrics (ad-libs, ooh, backing
                # voices), so it does not pull the next rows out of place
                words.append("*")
                index.append(None)
            for ui, u in enumerate(us):
                # a censored word: "anything" (star) when the timing AI has it, else a short neutral sound
                words.append(u["roman"] if star or not u.get("masked") else "a")
                index.append((li, ui))
        if star:
            words.append("*")
            index.append(None)
        if not any(index):
            if t0 or t1 is not None:
                return []
            sys.exit("✖ None of the lyrics could be read for alignment.")
        if em.shape[1] < sum(len(w) for w in words) * 1.05:
            raise ValueError("too long")
        with torch.inference_mode():
            spans = self.aligner(em[0], self.tokenizer(words))
        result = [{"text": lines[i], "words": [], "row": i} for i in range(len(lines))]
        for ix, sp in zip(index, spans):
            if ix is None:
                continue
            li, ui = ix
            u = per_line[li][ui]
            wd_ = {
                "text": u["disp"], "start": off + sp[0].start * self.ratio, "end": off + sp[-1].end * self.ratio,
                "score": self.span_score(sp, f0),
            }
            fr_ = syllable_fracs(u["roman"], sp, self.ratio)   # where its syllables begin: the wipe follows the voice
            if fr_ and len(syllable_pieces_text(u["disp"])) == len(fr_) + 1:
                wd_["syloff"] = fr_
            result[li]["words"].append(wd_)
        return [r for r in result if r["words"]]


_KANA_TBL = {c: chr(ord(c) - 0x60) for c in map(chr, range(0x30A1, 0x30F7))}   # katakana -> hiragana


def anchor_keys(text):
    """Sound keys for comparing lyrics with what the listening AI heard: English/Malay words, Chinese as
    toneless pinyin (so 什麼 = 什么), Japanese as hiragana, Korean syllables, Thai letters."""
    keys = []
    if KANA_RE.search(text) or (JAPANESE and HAN_RE.search(text)):
        try:
            global _kakasi
            if _kakasi is None:
                import pykakasi
                _kakasi = pykakasi.kakasi()
            for it in _kakasi.convert(text):
                o = it["orig"]
                if re.search(r"[A-Za-z0-9]", o):
                    keys += anchor_keys(o)
                else:
                    keys += [c for c in it["hira"] if "ぁ" <= c <= "ゟ" and c not in "ゃゅょぁぃぅぇぉっー"]
            return keys
        except Exception:
            pass
    for m in re.finditer(r"[A-Za-z0-9'’]+|&|[㐀-鿿]|[가-힯]|[ก-ฮ]|[ぁ-ヿ]", text):
        t = m.group(0)
        if t == "&":
            t = "and"                                  # Whisper writes "kiss & tell" (aespa - KISS N TELL)
        if t[0].isascii():
            t = re.sub(r"['’]", "", t.lower())
            if os.environ.get("RACE_INKEY", "1") == "1" and len(t) > 4 and t.endswith("in") and not t.endswith("ain"):
                t += "g"                               # sung "fuckin'" = written "fucking" (both sides alike)
            if t == "n":
                t = "and"                              # "kiss n tell" / "rock 'n' roll": Whisper writes "and"
            if t and EN_COARSE:
                t = en_coarse(t)
            if t:
                keys.append(t)
        elif HAN_RE.match(t):
            try:
                from pypinyin import lazy_pinyin
                keys.append(lazy_pinyin(t)[0])
            except Exception:
                keys.append(t)
        else:
            if KO_COARSE and HANGUL_SYL_RE.match(t):
                t = ko_coarse(t)
            keys.append(_KANA_TBL.get(t, t))
    return keys


# what the listening AI heard is compared by sound class, not spelling: Korean syllables by consonant class + vowel
# (끼리 heard 끼니, 시선 heard 지선), English words by their consonant outline in songs that are not English
# ("baddie" heard "body"). 35 team songs: Korean 81.8 -> 85.2 %; English songs keep exact words (94.8 vs 94.4 %)
KO_COARSE = os.environ.get("RACE_KOCOARSE", "1") == "1"
EN_COARSE = False                                  # set per song in align()
_EN_CLS = str.maketrans("bpdtgkcqfvszxjlrmn", "PPTTKKKKFFSSSSLRNN")


def en_coarse(w):
    """An English word as its consonant outline, for matching what the listening AI heard in singing
    ("baddie" = "body", "blessed" = "blast", "da" = "the"): th/ph/ck read as one sound, vowels, h, w, y
    and doubled letters dropped. Numbers stay as they are."""
    if not w.isalpha() or not w.isascii():
        return w
    w = w.lower()
    for a_, b_ in (("tch", "c"), ("ce", "se"), ("ci", "si"), ("cy", "sy"), ("th", "d"), ("ph", "f"), ("ck", "k"), ("gh", ""), ("wh", "w"), ("kn", "n")):
        w = w.replace(a_, b_)
    if len(w) > 2 and w.endswith("e"):
        w = w[:-1]
    out = ""
    for c in w.translate(_EN_CLS):
        if c.isupper() and not out.endswith(c):
            out += c
    return out or "A"
HANGUL_SYL_RE = re.compile(r"[가-힣]")
# consonants that the listening AI mixes up in singing (끼리 heard 끼니, 시선 heard 지선): one class each
_KO_ON = "KKNTTNMPPSSOSSSKTPO"        # 19 initials: ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ
_KO_FI = ["", "K", "K", "K", "N", "N", "N", "T", "N", "K", "N", "P", "T", "T", "P", "N", "N", "P", "P", "T", "T",
          "N", "T", "T", "K", "T", "P", "T"]   # 28 finals (none + 27)


def ko_coarse(c):
    """A Hangul syllable as a sound class: initial consonant class + the vowel + final class."""
    i = ord(c) - 0xAC00
    return f"{_KO_ON[i // 588]}{i % 588 // 28:02d}{_KO_FI[i % 28]}"


def heard_loops(words, min_rep=6):
    """Indexes of words inside a repetition loop of the listening AI: the same 1-3 words over and over, 6+
    times ("di la di la ..." x 200 in Kiss of Life - Sticky Love; it then heard nothing else for 30+ s)."""
    bad, i, n = set(), 0, len(words)
    key = [str(w[0]).strip().lower() for w in words]
    while i < n:
        for p in (1, 2, 3):
            j = i
            while j + p < n and key[j + p] == key[j]:
                j += 1
            if j - i >= min_rep * p:
                bad.update(range(i, j + p))
                i = j + p
                break
        else:
            i += 1
    return bad


def heard_keys(work, lang):
    """The whole song as the listening AI hears it, word by word, saved in the work folder."""
    f = work / f"heard_full_{lang or 'auto'}.json"
    words = None
    if f.exists():
        try:
            words = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            words = None
    retry = os.environ.get("RACE_HEARD_RETRY", "1") == "1"
    if words is None or (retry and words and not isinstance(words[-1], dict) and len(heard_loops(words)) >= 30):
        import whisper
        import torch
        step("Listening to the whole song (second opinion on the timing)")
        audio = whisper.load_audio(str(work / "vocals16k.wav"))
        dev = best_device()

        def listen(**kw):
            r = get_listener().transcribe(audio, language=lang, word_timestamps=True, fp16=(dev == "cuda"),
                                          condition_on_previous_text=False, **kw)
            return [[w["word"], float(w["start"]), float(w["end"]), float(w.get("probability", 0))]
                    for s in r["segments"] for w in s.get("words", [])]
        if words is None:
            words = listen(temperature=0.0)
        if retry and len(heard_loops(words)) >= 30:
            # stuck in a loop ("di la di la ..." x 200, then nothing else heard for 30+ s): Korean, Japanese,
            # Hokkien and Mandarin songs whose looped choruses had no anchor scored 70-85 %. Heard again with
            # a 30 s window that comes out too repetitive retried a little more freely (only those windows)
            torch.manual_seed(0)
            again = listen(temperature=(0.0, 0.2, 0.4, 0.6), compression_ratio_threshold=2.0,
                           logprob_threshold=None, no_speech_threshold=None)
            if len(heard_loops(again)) < len(heard_loops(words)):
                print(f"  (heard again: the listening AI had repeated itself for {len(heard_loops(words))} word(s))")
                words = again
            words = words + [{"retried": True}]        # marks the file, so it is not heard a third time
        f.write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
    words = [w for w in words if not isinstance(w, dict)]
    loop = heard_loops(words)
    if loop:
        print(f"  (the listening AI repeated itself for {len(loop)} word(s) — those are left out)")
    out = []
    for i, (w, s, e, p) in enumerate(words):
        if i in loop:
            continue
        if p < 0.2:
            continue
        ks = anchor_keys(w)
        for i, k in enumerate(ks):
            out.append((k, s + (e - s) * i / len(ks), s + (e - s) * (i + 1) / len(ks)))
    return out


def align(lines, vocals, work, device, lang=None):
    global JAPANESE, ENGLISH
    kana_rows = sum(1 for l in lines if KANA_RE.search(l))
    JAPANESE = kana_rows > 0
    if lang == "zh" and kana_rows < 0.5 * len(lines):
        # a Chinese song (Mandarin, Cantonese, Hokkien) with a few Japanese words (麗英 - 蝴蝶与花园: 爱されたい):
        # its Chinese stays Chinese. Read the Japanese way, 83 characters went missing from the .kas
        # (换头换尾 came out 换换) and the timing drifted; the kana alone are still read as kana
        JAPANESE = False
    # English words matched by their sound (sung_spelling): in English songs, and since Dec 19 2026 also the English
    # in K-pop / J-pop / Chinese songs (their English rows were the worst: Korean songs 79 % vs 86 % for the Korean
    # rows, Japanese 64 % vs 96 %). Not Malay: its words are not English and are read as written.
    # Korean songs: their English by all the sound rules too (5 team K-pop songs 81.4 -> 85.2 %: KISS OF LIFE 71 -> 84,
    # BIGBANG 83 -> 89; KIIIKIII POP OFF 87 -> 80). Japanese / Chinese songs only by the word list below (the rules
    # cost aespa KISS N TELL's "Dee da da dee" chorus: 75 -> 58 %)
    ENGLISH = (lang == "en") or (lang == "ko" and os.environ.get("RACE_ENMIX", "1") == "1")
    global ENGLISH_MIX
    ENGLISH_MIX = lang not in ("en", "ms", "id") and os.environ.get("RACE_ENMIX", "1") == "1"
    global EN_COARSE
    EN_COARSE = lang != "en" and os.environ.get("RACE_ENCOARSE", "1") == "1"
    if JAPANESE:
        print("  (Japanese lyrics detected — using Japanese readings)")
    em, ratio = get_emission(vocals, work, device)
    al = Aligner(em, ratio)
    al.work, al.lang = work, lang
    al.heard = None
    al.lrc_notes = []
    if os.environ.get("RACE_ANCHOR", "1") == "1":
        try:
            al.heard = heard_keys(work, lang)
        except Exception as ex:
            print(f"  (second listening skipped: {ex})")
    step("Matching lyrics to the singing")
    try:
        return al.rows(lines), al
    except ValueError:
        sys.exit("✖ The lyrics look longer than the song. Check you picked the right lyrics file.")


# ---------------------------------------------------------------- lyrics repair
def fill_repeats(lines, raw, al, max_block=4, min_ratio=0.75, min_p=0.4):
    """Singing with no lyrics on it, where the listening AI heard lyric rows that ARE in the lyrics file
    (a chorus written once but sung twice: DIIV - DARE ME "Who might / Who might / Dare me to try"):
    those rows are put in again there. Only rows already in the lyrics are ever added (the listening AI
    also 'hears' things that are not sung, e.g. a phrase looping over an outro), whole blocks of up to
    max_block rows in a row, at least min_ratio of their words heard in order with average sureness >= min_p.
    Returns (new lines, [(time, [rows added])])."""
    from difflib import SequenceMatcher
    H = getattr(al, "heard", None)
    if not H or not raw:
        return lines, []
    spans = sorted((r["words"][0]["start"], r["words"][-1]["end"], r["row"]) for r in raw if r.get("words"))
    covered = lambda t: any(a - 0.4 <= t <= b + 0.4 for a, b, _ in spans)
    # heard words not under any lyric row, in runs (a pause of 1.5 s ends a run)
    free = [(i, h) for i, h in enumerate(H) if not covered(h[1])]
    runs, cur = [], []
    for i, h in free:
        if cur and (h[1] - cur[-1][1][2] > 1.5 or i != cur[-1][0] + 1):
            runs.append(cur)
            cur = []
        cur.append((i, h))
    if cur:
        runs.append(cur)
    # the blocks of the lyrics that may be sung again: 1-4 rows in a row, each block once
    blocks, seen = [], set()
    for s in range(len(lines)):
        for n in range(1, max_block + 1):
            b = tuple(lines[s:s + n])
            if len(b) < n or b in seen:
                continue
            keys = [k for l in b for k in anchor_keys(l)]
            if len(keys) >= 2:
                seen.add(b)
                blocks.append((b, keys))
    added = []

    def search(run):
        if len(run) < 2:
            return
        rk, owner = [], []
        for j, (_, h) in enumerate(run):
            for k in anchor_keys(h[0]):
                rk.append(k)
                owner.append(j)
        best = None
        for b, keys in blocks:
            if len(keys) > len(rk) + 2:
                continue
            sm = SequenceMatcher(None, keys, rk, autojunk=False)
            m = [(blk.a + x, blk.b + x) for blk in sm.get_matching_blocks() for x in range(blk.size)]
            if len(m) < max(2, min_ratio * len(keys)):
                continue
            ps = [float(run[owner[y]][1][3]) if len(run[owner[y]][1]) > 3 else 1.0 for _, y in m]
            if sum(ps) / len(ps) < min_p:
                continue
            score = (len(m), -abs(len(keys) - len(rk)))
            if best is None or score > best[0]:
                best = (score, b, owner[m[0][1]], owner[m[-1][1]])
        if not best:
            return
        _, b, j0, j1 = best
        added.append((run[j0][1][1], list(b)))
        search(run[:j0])                               # more singing before / after it in the same gap
        search(run[j1 + 1:])

    for run in runs:
        search(run)
    if not added:
        return lines, []
    # put each block in by time: after the last row that starts before it
    starts = {r["row"]: r["words"][0]["start"] for r in raw if r.get("words")}
    new = list(lines)
    for t, b in sorted(added, key=lambda x: -x[0]):
        after = max([ri for ri, s in starts.items() if s < t], default=-1)
        new[after + 1:after + 1] = b
    return new, sorted(added)


def voice_activity(work):
    """Where someone is singing, 50 steps a second, from the separated vocals."""
    import wave
    import numpy as np
    vf = work / "vocals16k.wav"
    if not vf.exists():
        return None
    with wave.open(str(vf)) as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
    hop = sr // 50
    n = len(x) // hop
    if not n:
        return None
    e = np.sqrt((x[:n * hop].reshape(n, hop) ** 2).mean(1))
    v = e > np.percentile(e, 95) * 0.12
    return np.convolve(v.astype(float), np.ones(5) / 5, "same") > 0.4


def find_gaps(v, spans, min_len=2.0):
    """Singing not covered by any lyric row: [(start, length)]"""
    import numpy as np
    n = len(v)
    cover = np.zeros(n, bool)
    for a_, b_ in spans:
        cover[max(0, int((a_ - 0.3) * 50)):min(n, int((b_ + 0.3) * 50))] = True
    unc = v & ~cover
    gaps, i = [], 0
    while i < n:
        if unc[i]:
            j = i
            while j < n and unc[j]:
                j += 1
            if j - i >= min_len * 50:
                gaps.append((i / 50, (j - i) / 50))
            i = j
        else:
            i += 1
    return gaps


def judge(rows, v, max_len=14):
    """Problems with an alignment, and one number to compare alignments (lower = better)."""
    import numpy as np
    R_ = finish_timing(rows, 0.0)                    # lyric rows
    D = finish_timing(regroup(rows, max_len), 0.0)   # screen lines, as the video shows them
    sc = [l["score"] for l in R_]
    lost = [i for i, s_ in enumerate(sc) if s_ < 0.05]
    idx = np.where(v)[0]
    end_voice = idx[-1] / 50 if len(idx) else 1e9
    after = [i for i, l in enumerate(R_) if l["start"] > end_voice + 2]
    silent = 0
    for l in D:
        a_, b_ = int(l["start"] * 50), max(int(l["end"] * 50), int(l["start"] * 50) + 1)
        if b_ <= len(v) and v[a_:b_].mean() < 0.2:
            silent += 1
    gaps = find_gaps(v, [(l["start"], l["end"]) for l in D])
    gap_secs = sum(d for _, d in gaps)
    J = sum(d for _, d in gaps if d >= 3) + 3 * len(lost) + 4 * len(after) + 2 * silent \
        - 2 * sum(sc) / max(1, len(sc))
    # rows stretched thin over a long stretch of singing they don't match: something is missing there
    weak = [(l["start"], l["end"]) for l in R_ if l["score"] < 0.35 and l["end"] - l["start"] >= 6]
    return {"J": J, "gaps": gaps, "lost": lost, "after": after, "T": R_, "weak": weak,
            "silent": silent, "gap_secs": gap_secs}


def severity(rows, v, max_len=14):
    """How bad the lyrics check would be for this alignment: 100 per ❌, 10 per ⚠, 0 = passes."""
    L = finish_timing(regroup(rows, max_len), 0.0)
    rep = lyrics_check(rows, L, None, 0.0, v)
    return sum(100 if r.startswith("❌") else 10 if r.startswith("⚠") else 0 for r in rep)


VOCALISE_RE = re.compile(r"^(?:\s*(?:o+h+|o+|a+h+|a+|u+h+|ooh+|woah?|whoa|ye+a+h*|yeh|hm+|mm+|la+|na+|da+|ha+|hey|uh+|"
                         r"huh|ho+|he+|hm+m*|uh-huh|mm-hm+)\s*[-,.!~]*\s*)+$", re.I)


def keep_row(lines, k, span, al):
    """Never leave out a lyric row that is (a) only a vocalise (Ooh, Yeah, Hmm, La la: sung softly, the
    matching AI scores them low, keeping one costs nothing) or (b) heard by the listening AI right where it
    belongs (between the rows before and after it) — SARAH SUHAIRI "Ooh", DIA TENXI - SENCY."""
    if VOCALISE_RE.match(lines[k] or ""):
        return True
    H = getattr(al, "heard", None)
    if not H:
        return False
    keys = anchor_keys(lines[k])
    if len(keys) < 2:
        return False
    prev = [span[j][1] for j in range(k - 1, -1, -1) if j in span][:1]
    nxt = [span[j][0] for j in range(k + 1, len(lines)) if j in span][:1]
    t0 = (prev[0] if prev else 0.0) - 1.0
    t1 = (nxt[0] if nxt else 1e9) + 1.0
    near = [h[0] for h in H if t0 <= h[1] <= t1]
    # the row's words in order among what was heard there (longest common subsequence)
    import difflib
    sm = difflib.SequenceMatcher(None, keys, near, autojunk=False)
    got = sum(b.size for b in sm.get_matching_blocks())
    return got >= max(2, 0.7 * len(keys))


def place_vocalise(rows, v):
    """A row that is only a vocalise (Ooh, Yeah, La la) and landed where nobody sings is moved onto the
    singing nearby that no other row covers (SARAH SUHAIRI: "Ooh" sung at 0:06.5-0:08.8, put at 0:09.4)."""
    import numpy as np
    if v is None or not rows:
        return rows
    n = len(v)
    out = [dict(r, words=[dict(w) for w in r["words"]]) for r in rows]
    for i, r in enumerate(out):
        if not VOCALISE_RE.match(r["text"] or "") or not r["words"]:
            continue
        s, e = r["words"][0]["start"], r["words"][-1]["end"]
        a_, b_ = int(s * 50), max(int(e * 50), int(s * 50) + 1)
        if b_ > n or v[a_:b_].mean() >= 0.4:
            continue                                   # it is on singing already
        lo = out[i - 1]["words"][-1]["end"] if i else 0.0
        hi = out[i + 1]["words"][0]["start"] if i + 1 < len(out) else n / 50
        seg = v[int(lo * 50):int(hi * 50)]
        best, j = None, 0
        while j < len(seg):                            # longest stretch of singing between the neighbours
            if seg[j]:
                k = j
                while k < len(seg) and seg[k]:
                    k += 1
                if best is None or k - j > best[1] - best[0]:
                    best = (j, k)
                j = k
            else:
                j += 1
        if not best or best[1] - best[0] < 15:         # under 0.3 s: nothing to move to
            continue
        t0, t1 = lo + best[0] / 50, lo + best[1] / 50
        W = r["words"]
        for k, w in enumerate(W):
            w["start"] = t0 + (t1 - t0) * k / len(W)
            w["end"] = t0 + (t1 - t0) * (k + 1) / len(W)
    return out


def unsqueeze(rows, v, short=0.08, min_run=3):
    """3+ words in a row squeezed into a blink (JEGEG BULAN "wa-wa-wa-wa we-we-we-we": 8 syllables put in
    0.35 s, sung over 1.7 s) are spread over the singing they belong to: from the first of them to where the
    voice stops (or the next word starts)."""
    if v is None:
        return rows
    n = len(v)
    out = [dict(r, words=[dict(w) for w in r["words"]]) for r in rows]
    flat = [(ri, k) for ri, r in enumerate(out) for k in range(len(r["words"]))]
    i = 0
    while i < len(flat):
        ri, k = flat[i]
        W = out[ri]["words"]
        if W[k]["end"] - W[k]["start"] > short:
            i += 1
            continue
        j = i
        while j < len(flat) and flat[j][0] == ri:
            w = out[ri]["words"][flat[j][1]]
            if w["end"] - w["start"] > short:
                break
            j += 1
        run = [out[ri]["words"][flat[x][1]] for x in range(i, j)]
        if len(run) >= min_run:
            t0 = run[0]["start"]
            nxt = out[flat[j][0]]["words"][flat[j][1]]["start"] if j < len(flat) else n / 50
            # end: the next word, or where the singing stops (a quiet 0.3 s), whichever comes first
            f = int(t0 * 50)
            while f < min(n, int(nxt * 50)):
                if not v[f] and not v[f:f + 15].any():
                    break
                f += 1
            t1 = min(nxt - 0.02, f / 50)
            if t1 - t0 > (run[-1]["end"] - t0) + 0.2 and t1 - t0 >= 0.12 * len(run):
                wts = [max(1, len(re.sub(r"\W", "", w["text"]))) for w in run]
                tot, acc = sum(wts), 0
                for w, wt in zip(run, wts):
                    w["start"] = t0 + (t1 - t0) * acc / tot
                    acc += wt
                    w["end"] = t0 + (t1 - t0) * acc / tot
        i = max(j, i + 1)
    for r in out:
        if r["words"]:
            r["start"], r["end"] = r["words"][0]["start"], r["words"][-1]["end"]
    return out


def paren_groups(words):
    """Index lists of the words inside ( ) / （ ） in one row."""
    groups, cur, depth = [], [], 0
    for i, w in enumerate(words):
        inside = None                     # inside the brackets when its first letter comes (not "kuterima (")
        for ch in w["text"]:
            if ch in "(（":
                depth += 1
            elif ch in ")）":
                depth = max(0, depth - 1)
            elif inside is None and (ch.isalnum() or is_mark(ch)):
                inside = depth > 0
        if inside:
            cur.append(i)
        elif cur:
            groups.append(cur)
            cur = []
        if depth == 0 and cur and inside:
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    return groups


def paren_check(rows, al, min_score=None, min_heard=0.5):
    """Words in brackets — backing voices, echoes, ad-libs ("Memang sukar untuk kuterima (memang)") — are kept
    only when they are sung where they were matched: the singing matches them (score) or the listening AI
    heard them there. Unheard ones are left out, and the rest of that row is matched again without them, so
    they no longer take time from the real words. Returns (rows, kept, dropped)."""
    import difflib
    if al is None:
        return rows, [], []
    if min_score is None:
        min_score = float(os.environ.get("RACE_PAREN_SCORE", "0.12"))
    H = getattr(al, "heard", None) or []
    out, kept, dropped = [], [], []
    for r in rows:
        W = r["words"]
        groups = paren_groups(W)
        if not groups:
            out.append(r)
            continue
        drop = set()
        for g in groups:
            ws = [W[i] for i in g]
            sc = sum(w.get("score", 0) for w in ws) / len(ws)
            keys = [k for w in ws for k in anchor_keys(w["text"])]
            near = [h[0] for h in H if ws[0]["start"] - 0.6 <= h[1] <= ws[-1]["end"] + 0.6]
            hf = 0.0
            if keys:
                sm = difflib.SequenceMatcher(None, keys, near, autojunk=False)
                hf = sum(b.size for b in sm.get_matching_blocks()) / len(keys)
            txt = "".join(w["text"] for w in ws).strip()
            if not txt.startswith(("(", "（")):
                txt = "(" + txt                              # (the bracket sits on the word before it)
            if sc >= min_score or hf >= min_heard:
                kept.append((ws[0]["start"], txt, sc, hf))
            else:
                dropped.append((ws[0]["start"], txt, sc, hf))
                drop |= set(g)
        if not drop:
            out.append(r)
            continue
        rest = [w for i, w in enumerate(W) if i not in drop]
        if not rest:
            continue                                         # the whole row was an unheard bracket: left out
        text = re.sub(r"\s*[(（][^)）]*[)）]\s*", " ", r["text"]).strip()
        text = re.sub(r"\s{2,}", " ", text)
        new = None
        try:                                                 # the rest matched again, in the same stretch
            res = al.align_window([text], W[0]["start"] - 0.3, W[-1]["end"] + 0.3)
            if len(res) == 1 and len(res[0]["words"]) == len(rest):
                new = res[0]["words"]
        except Exception:
            new = None
        if new is None:
            new = [dict(w) for w in rest]
            new[-1]["text"] = new[-1]["text"].rstrip()
        out.append(dict(r, text=text, words=new))
    return out, kept, dropped


def compact_torn(rows, al, max_gap=2.5):
    """A sung line spread over many seconds with a long hole inside (DERIK FEIN - SUN: "I just" at 2:11,
    "want a little sun" at 2:19 — a backing voice pulled the end away) is matched again in a short window
    from its first word and in one up to its last word; the one the listening AI heard there (then the
    better match) is kept."""
    if al is None or not rows:
        return rows, []
    import difflib
    H = getattr(al, "heard", None) or []
    out = [dict(r, words=[dict(w) for w in r["words"]]) for r in rows]
    fixed = []

    def heard_frac(r, t0, t1):
        keys = anchor_keys(r["text"])
        near = [h[0] for h in H if t0 - 0.5 <= h[1] <= t1 + 0.5]
        if not keys:
            return 0.0
        sm = difflib.SequenceMatcher(None, keys, near, autojunk=False)
        return sum(b.size for b in sm.get_matching_blocks()) / len(keys)

    def sc(W):
        return sum(w.get("score", 0) for w in W) / max(1, len(W))

    for i, r in enumerate(out):
        W = r["words"]
        if len(W) < 2:
            continue
        gaps = [W[j + 1]["start"] - W[j]["end"] for j in range(len(W) - 1)]
        if max(gaps) <= max_gap:
            continue
        lo = out[i - 1]["words"][-1]["end"] if i and out[i - 1]["words"] else 0.0
        hi = out[i + 1]["words"][0]["start"] if i + 1 < len(out) and out[i + 1]["words"] else W[-1]["end"] + 1
        need = max(2.0, 0.45 * len(W) + 1.0)                  # room to sing the line at a normal pace
        cands = []
        for t0, t1 in ((max(lo, W[0]["start"] - 0.3), min(hi - 0.05, W[0]["start"] + need)),
                       (max(lo, W[-1]["end"] - need), min(hi - 0.05, W[-1]["end"] + 0.3))):
            if t1 - t0 < 0.8:
                continue
            try:
                new = al.align_window([r["text"]], t0, t1)
            except Exception:
                continue
            if len(new) != 1 or len(new[0]["words"]) != len(W):
                continue
            NW = new[0]["words"]
            cands.append((heard_frac(r, NW[0]["start"], NW[-1]["end"]), sc(NW), NW))
        if not cands:
            continue
        if os.environ.get("RACE_TORNDBG") == "1":
            print(f"  [torn] {r['text'][:30]} at {W[0]['start']:.1f}: old heard "
                  f"{heard_frac(r, W[0]['start'], W[-1]['end']):.2f} score {sc(W):.2f}; cands",
                  [(round(c[0], 2), round(c[1], 2), round(c[2][0]['start'], 1)) for c in cands])
        hf, s_, NW = max(cands, key=lambda c: (round(c[0], 2), c[1]))
        if hf + 0.01 >= heard_frac(r, W[0]["start"], W[-1]["end"]) and s_ >= sc(W) - 0.1:
            fixed.append((W[0]["start"], NW[0]["start"], r["text"]))
            r["words"] = NW
    return out, fixed


def pull_into_gaps(rows, al, v, min_gap=1.5):
    """Singing with no lyric row on it, right next to a row the matching put far away, usually means that row
    belongs there: the last row of a song or of a verse gets dragged onto the outro (ZYNAKAL - BELI JIWA
    "ku yang ambik alih" sung at 2:49, put at 3:07; AIN SYAKIRAH "semakin ku cuba lupa" 3:48 put at 3:59).
    The row (or the 2-3 rows around it) are matched again inside that singing and moved when they fit
    there at least as well, and the listening AI does not say otherwise."""
    if v is None or not rows or al is None:
        return rows, []
    import difflib
    rows = [dict(r, words=[dict(w) for w in r["words"]]) for r in rows]
    H = getattr(al, "heard", None) or []
    moved = []

    def sc(rs):
        ws = [w for r in rs for w in r["words"]]
        return sum(w.get("score", 0) for w in ws) / max(1, len(ws))

    def heard_frac(rs, t0, t1):
        keys = [k for r in rs for k in anchor_keys(r["text"])]
        near = [h[0] for h in H if t0 - 0.5 <= h[1] <= t1 + 0.5]
        if not keys:
            return 0.0
        sm = difflib.SequenceMatcher(None, keys, near, autojunk=False)
        return sum(b.size for b in sm.get_matching_blocks()) / len(keys)

    for _ in range(4):
        spans = [(r["words"][0]["start"], r["words"][-1]["end"]) for r in rows if r["words"]]
        gaps = find_gaps(v, spans, min_len=min_gap)
        dbg = os.environ.get("RACE_PULLDBG") == "1"
        if dbg:
            print("  [pull] gaps", [(round(a_, 1), round(b_, 1)) for a_, b_ in gaps])
        done = False
        for gs, gl in gaps:
            ge = gs + gl
            after = [i for i, r in enumerate(rows) if r["words"] and r["words"][0]["start"] >= ge - 0.3]
            before = [i for i, r in enumerate(rows) if r["words"] and r["words"][-1]["end"] <= gs + 0.3]
            tries = []
            if after:
                k = after[0]
                if rows[k]["words"][0]["start"] - ge > 2.0:          # row sits well after the singing
                    for m in range(k, min(k + 3, len(rows))):
                        nxt = rows[m + 1]["words"][0]["start"] if m + 1 < len(rows) else 1e9
                        lo = rows[k - 1]["words"][-1]["end"] if k else 0.0
                        tries.append((k, m, max(lo, gs - 0.4), min(nxt - 0.05, rows[m]["words"][-1]["end"],
                                                                    ge + 0.8 + 2.0 * (m - k))))
            if before:
                k = before[-1]
                if gs - rows[k]["words"][-1]["end"] > 2.0:           # row sits well before the singing
                    for j in range(k, max(-1, k - 3), -1):
                        prv = rows[j - 1]["words"][-1]["end"] if j else 0.0
                        hi = rows[k + 1]["words"][0]["start"] - 0.05 if k + 1 < len(rows) else ge + 1.0
                        tries.append((j, k, max(prv, rows[j]["words"][0]["start"], gs - 0.4 - 2.0 * (k - j)),
                                      min(hi, ge + 0.6)))
            best = None
            for a_, b_, t0, t1 in tries:
                if t1 - t0 < 0.5:
                    continue
                old = rows[a_:b_ + 1]
                try:
                    new = al.align_window([r["text"] for r in old], t0, t1)
                except Exception:
                    continue
                if len(new) != len(old):
                    continue
                ns = new[0]["words"][0]["start"]
                ne = new[-1]["words"][-1]["end"]
                if dbg:
                    print(f"  [pull] gap {gs:.1f}+{gl:.1f} rows {a_}-{b_} win {t0:.1f}-{t1:.1f} -> {ns:.1f}-{ne:.1f}"
                          f" score {sc(new):.2f} vs {sc(old):.2f} heard {heard_frac(new, ns, ne):.2f} vs "
                          f"{heard_frac(old, old[0]['words'][0]['start'], old[-1]['words'][-1]['end']):.2f}")
                # the moved rows must really be on the unlyricked singing
                if not (ns < ge and ne > gs):
                    continue
                hn, ho = heard_frac(new, ns, ne), heard_frac(old, old[0]["words"][0]["start"], old[-1]["words"][-1]["end"])
                gain = sc(new) - sc(old)
                # only with the listening AI's word for it: it heard the row there (DOLLA - UGLY: the first rap
                # row would otherwise have gone onto the spoken intro)
                if gain < -0.03 or hn < 0.4 or hn < ho:
                    continue
                if best is None or gain + (hn - ho) > best[0]:
                    best = (gain + (hn - ho), a_, b_, new)
            if best:
                _, a_, b_, new = best
                for r_old, r_new in zip(rows[a_:b_ + 1], new):
                    if len(r_new["words"]) == len(r_old["words"]):
                        moved.append((r_old["words"][0]["start"], r_new["words"][0]["start"], r_old["text"]))
                        r_old["words"] = r_new["words"]
                done = True
                break
        if not done:
            break
    return rows, moved


def drop_unsung(lines, ids, al, v, max_len=14):
    """Leave out lyric rows that are never sung in this video (extra verses, a chorus sung fewer
    times than written). A row is only left out if the whole song then lines up clearly better."""
    cur = al.rows(lines)
    st = judge(cur, v, max_len)
    changes = []
    for _ in range(6):
        sev = severity(cur, v, max_len)
        if sev == 0:
            break                                  # the check already passes: leave the lyrics alone
        bad = sorted(set(st["lost"]) | set(st["after"]))
        runs, i = [], 0
        while i < len(bad):
            j = i
            while j + 1 < len(bad) and bad[j + 1] == bad[j] + 1:
                j += 1
            runs.append((bad[i], bad[j] + 1))
            i = j + 1
        best = None
        span = {r["row"]: (r["words"][0]["start"], r["words"][-1]["end"]) for r in cur}
        for a_, b_ in runs:
            for x, y in [(a_, b_)] + ([(c, c + 1) for c in range(a_, b_)] if b_ - a_ > 1 else []):
                nl = lines[:x] + lines[y:]
                if not nl:
                    continue
                if any(keep_row(lines, k, span, al) for k in range(x, y)):
                    continue
                try:
                    r = al.rows(nl)
                except ValueError:
                    continue
                s_ = judge(r, v, max_len)
                # only if the lyrics check itself comes out better, and nothing new is flagged on screen
                if severity(r, v, max_len) >= sev or s_["silent"] > st["silent"] or \
                        s_["gap_secs"] > st["gap_secs"] + 0.5:
                    continue
                if s_["J"] < st["J"] - 2 and (best is None or s_["J"] < best[0]["J"]):
                    best = (s_, nl, ids[:x] + ids[y:], r,
                            {"kind": "drop", "rows": [n for n in ids[x:y] if n > 0], "at": st["T"][x]["start"]})
        if best is None:
            break
        st, lines, ids, cur, d = best
        changes.append(d)
    return lines, ids, cur, changes


# ---------------------------------------------------------------- listening for missing lyrics
LANG_CODES = {
    "malay": "ms", "melayu": "ms", "bm": "ms", "马来": "ms", "english": "en", "inggeris": "en", "英语": "en",
    "英文": "en", "印尼": "id", "菲律宾": "tl",
    # (not a bare 日 / 华: they turn up in dates and names, e.g. "11月24日")
    "japanese": "ja", "日语": "ja", "日文": "ja", "mandarin": "zh", "chinese": "zh", "华语": "zh", "中文": "zh", "国语": "zh",
    "cantonese": "zh", "粤": "zh", "hokkien": "zh", "闽南": "zh", "福建": "zh", "korean": "ko", "韩": "ko",
    "tamil": "ta", "thai": "th", "泰": "th", "vietnamese": "vi", "越": "vi", "hindi": "hi",
    "indonesian": "id", "indonesia": "id", "tagalog": "tl", "filipino": "tl",
}
NOISE_RE = re.compile(r"(thank(s| you) for watching|subscribe|subtitles? by|字幕|請不吝|请不吝|ご視聴|music|♪)", re.I)
_WHISPER = None


def song_language(name, lines):
    n = name.lower()
    for k, v in LANG_CODES.items():
        if k in n:
            return v
    text = "".join(lines)
    if KANA_RE.search(text):
        return "ja"
    if HAN_RE.search(text):
        return "zh"
    return None


def get_listener():
    """The speech-recognition AI (Whisper). Installed and downloaded the first time it's needed."""
    global _WHISPER
    if _WHISPER is None:
        try:
            import whisper
        except ImportError:
            print("  (adding the listening AI — one-time download, a few minutes)", flush=True)
            subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "openai-whisper"], check=True)
            import whisper
        _WHISPER = whisper.load_model(os.environ.get("RACE_LISTENER", "medium"), device=best_device())
    return _WHISPER


def whisper_rows(lines, work, lang):
    """The listening AI's own forced alignment of the lyric rows (stable-ts): [row start, ...] or None. Saved in
    the work folder per lyrics, so a re-run does not align again."""
    import hashlib
    key = hashlib.sha1(("\n".join(lines) + f"|{lang}|{os.environ.get('RACE_LISTENER', 'medium')}").encode("utf-8")).hexdigest()[:10]
    f = Path(work) / f"walign_{key}.json"
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            pass
    try:
        import stable_whisper
    except ImportError:
        print("  (adding the listening AI's lyric aligner — one-time, small)", flush=True)
        # --no-deps: it needs only Whisper and torch, already here (a full install could change torch)
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--no-deps", "stable-ts"], check=True)
        import stable_whisper
    # its own copy of the listening AI (stable-ts changes the model it is given; the listening steps need theirs)
    model = stable_whisper.load_model(os.environ.get("RACE_LISTENER", "medium"), device=best_device())
    try:
        res = model.align(str(Path(work) / "vocals16k.wav"), "\n".join(lines), language=lang, original_split=True,
                          verbose=None)
    finally:
        del model
        try:
            import torch
            torch.cuda.empty_cache()
        except Exception:
            pass
    segs = list(res.segments)
    if len(segs) != len(lines):
        return None
    out = [float(sg.start) for sg in segs]
    f.write_text(json.dumps(out), encoding="utf-8")
    return out


def second_opinion(raw, lines, work, lang, al, min_dis=0.6, margin=0.05, min_agree=0.3):
    """Rows where the timing AI and the listening AI's own alignment disagree: when the same row is sung
    elsewhere and both agree there (a copy to trust), the start whose music matches that copy wins.
    Repeated choruses that drifted 1-10 s (aespa - KISS N TELL: 51.6 -> 76.6 % of rows within 0.3 s) come back;
    rows with no trusted copy keep the timing AI's start. Returns (rows, how many moved)."""
    import numpy as np
    if lang in ("ms", "id") or not raw:
        return raw, 0                       # its Malay alignment is poor (a third of rows right): not asked
    W = whisper_rows(lines, work, lang)
    if not W:
        return raw, 0
    by_row = {r.get("row"): k for k, r in enumerate(raw) if r.get("words") and r.get("row") is not None}
    st = {ri: raw[k]["words"][0]["start"] for ri, k in by_row.items() if 0 <= ri < len(W)}
    if not st or sum(1 for ri, t in st.items() if abs(t - W[ri]) <= 0.3) < min_agree * len(st):
        return raw, 0                       # the two disagree on most rows: no copy is trustworthy enough
    nt = [re.sub(r"[\W_]+", "", l.lower()) for l in lines]
    U = al._music()

    def sim(t0, t1, lag, reach=0.25):
        f0, f1 = int(t0 * 100), int(t1 * 100)
        if f0 < 0 or f1 > len(U):
            return -1.0
        A = U[f0:f1]
        w = max(1, int((np.abs(A).sum(1) > 0).sum()))
        best = -1.0
        for g in range(int((lag - reach) * 100), int((lag + reach) * 100) + 1, 2):
            if 0 <= f0 + g and f1 + g <= len(U):
                best = max(best, float((A * U[f0 + g:f1 + g]).sum()) / w)
        return best

    moves = {}
    for ri, r in st.items():
        w = W[ri]
        if abs(r - w) < min_dis or not nt[ri]:
            continue
        trusted = [j for j in st if j != ri and nt[j] == nt[ri] and abs(st[j] - W[j]) <= 0.3]
        if not trusted:
            continue
        vr = vw = -1.0
        for j in trusted:
            e_ = raw[by_row[j]]["words"][-1]["end"]
            t0, t1 = st[j] - 0.2, max(st[j] + 2.0, e_ + 0.3)
            vr, vw = max(vr, sim(t0, t1, r - st[j])), max(vw, sim(t0, t1, w - st[j]))
        if vw > vr + margin:
            moves[ri] = w - r
    out = [dict(r, words=[dict(x) for x in r["words"]]) for r in raw]
    done = 0
    for ri, d in sorted(moves.items()):
        k = by_row[ri]
        new0 = out[k]["words"][0]["start"] + d
        prev = out[k - 1]["words"][0]["start"] if k > 0 and out[k - 1]["words"] else -1e9
        nxt = out[k + 1]["words"][0]["start"] if k + 1 < len(out) and out[k + 1]["words"] and (k + 1) not in \
            {by_row[x] for x in moves} else 1e9
        if not (prev < new0 < nxt):
            continue                         # would leave the order of the rows
        for x in out[k]["words"]:
            x["start"] += d
            x["end"] += d
        if k > 0 and out[k - 1]["words"] and out[k - 1]["words"][-1]["end"] > new0:
            out[k - 1]["words"][-1]["end"] = max(out[k - 1]["words"][-1]["start"] + 0.05, new0)
        done += 1
    return out, done


def stretch_opinion(raw, lines, work, lang, al, min_dis=0.8, margin=0.1, one=3.0, weak_pen=0.5):
    """Stretches of rows (one or more in a row) where the timing AI and the listening AI's own alignment are
    min_dis+ seconds apart: the whole stretch takes the listening AI's starts when more of its words were heard
    there (by margin per row; a lone row needs `one` times that). A chant no one can hear ("Dee da da dee") is
    carried by the heard rows around it. A row of ours that cannot be right (its words squeezed into a blink, or
    torn 2.5 s+ apart: aespa - KISS N TELL's last chorus) counts weak_pen less. 35 team songs: Korean 85.2 -> 86.8 %,
    Japanese 90.3 -> 91.3 %, English 96.0 -> 96.7 %, Hokkien 95.2 -> 96.2 %, no language lower.
    Returns (rows, how many moved)."""
    if lang in ("ms", "id") or not raw or not getattr(al, "heard", None):
        return raw, 0
    W = whisper_rows(lines, work, lang)
    if not W:
        return raw, 0
    out = [dict(r, words=[dict(x) for x in r["words"]]) for r in raw]
    idx = [k for k, r in enumerate(out) if r.get("words") and r.get("row") is not None and 0 <= r["row"] < len(W)]

    def share(k, t):
        r = out[k]
        L = max(0.5, r["words"][-1]["end"] - r["words"][0]["start"])
        return al._heard_share(r["text"] or lines[r["row"]], t, t + L) or 0.0

    def weak(k):
        st = [x["start"] for x in out[k]["words"]]
        if len(st) < 3:
            return False
        du = sorted(b - a for a, b in zip(st, st[1:]))
        return du[len(du) // 2] < 0.08 or du[-1] > 2.5

    def far(k):
        return abs(out[k]["words"][0]["start"] - (W[out[k]["row"]] - 0.08)) >= min_dis

    moved, i = 0, 0
    while i < len(idx):
        if not far(idx[i]):
            i += 1
            continue
        j = i
        while j + 1 < len(idx) and far(idx[j + 1]):
            j += 1
        run = idx[i:j + 1]
        new = [W[out[k]["row"]] - 0.08 for k in run]
        sa = sum(share(k, out[k]["words"][0]["start"]) - (weak_pen if weak(k) else 0.0) for k in run)
        sw = sum(share(k, t) for k, t in zip(run, new))
        prev_end = out[idx[i - 1]]["words"][-1]["start"] if i > 0 else -1e9
        next_st = out[idx[j + 1]]["words"][0]["start"] if j + 1 < len(idx) else 1e9
        in_order = all(b > a for a, b in zip(new, new[1:])) and prev_end < new[0] and new[-1] < next_st
        if in_order and sw > sa + margin * len(run) * (one if len(run) == 1 else 1.0):
            for k, t in zip(run, new):
                d = t - out[k]["words"][0]["start"]
                for x in out[k]["words"]:
                    x["start"] += d
                    x["end"] += d
                moved += 1
            # nothing runs into the moved rows
            for a_, b_ in zip(idx, idx[1:]):
                if out[a_]["words"][-1]["end"] > out[b_]["words"][0]["start"]:
                    out[a_]["words"][-1]["end"] = max(out[a_]["words"][-1]["start"] + 0.05, out[b_]["words"][0]["start"])
        i = j + 1
    return out, moved


def hear(work, t0, t1, lang):
    """What the singer sings between t0 and t1, as text segments (from the separated vocals)."""
    import wave
    import numpy as np
    with wave.open(str(work / "vocals16k.wav")) as w:
        sr = w.getframerate()
        w.setpos(int(max(0, t0) * sr))
        x = np.frombuffer(w.readframes(int((t1 - max(0, t0)) * sr)), dtype=np.int16).astype(np.float32) / 32768
    if len(x) < sr:
        return []
    r = get_listener().transcribe(x, language=lang, fp16=False, temperature=0.0,
                                  condition_on_previous_text=False, no_speech_threshold=0.6)
    out = []
    for sg in r.get("segments", []):
        t = sg.get("text", "").strip()
        if (t and not NOISE_RE.search(t) and sg.get("no_speech_prob", 0) < 0.6
                and sg.get("avg_logprob", 0) > -1.2 and sg.get("compression_ratio", 1) < 2.4):
            out.append(t)
    return out


def hear_song(work, lang):
    """Everything the singer sings, word by word with times (from the separated vocals). Saved, so a
    re-run doesn't listen again."""
    import wave
    import numpy as np
    vf = work / "vocals16k.wav"
    cache = work / f"heard_{lang or 'auto'}.json"
    key = f"{vf.stat().st_size}|{int(vf.stat().st_mtime)}|{os.environ.get('RACE_LISTENER', 'medium')}"
    if cache.exists():
        try:
            c = json.loads(cache.read_text(encoding="utf-8"))
            if c.get("key") == key:
                return c["words"]
        except Exception:
            pass
    step("Checking the lyrics: the AI listens to the whole song (a few minutes)")
    with wave.open(str(vf)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    r = get_listener().transcribe(x, language=lang, fp16=False, temperature=0.0, word_timestamps=True,
                                  condition_on_previous_text=False, no_speech_threshold=0.6)
    words = []
    for sg in r.get("segments", []):
        if (NOISE_RE.search(sg.get("text", "")) or sg.get("no_speech_prob", 0) > 0.6
                or sg.get("compression_ratio", 1) > 2.4):
            continue
        for wd in sg.get("words", []):
            t = wd.get("word", "").strip()
            if t:
                words.append({"w": t, "s": float(wd["start"]), "e": float(wd["end"]), "p": float(wd.get("probability", 0))})
    cache.write_text(json.dumps({"key": key, "words": words}, ensure_ascii=False), encoding="utf-8")
    return words


def _norm_tokens(text):
    """Comparable units: words for spaced scripts (lower case, no marks), characters for Chinese etc."""
    from unidecode import unidecode
    out = []
    for a_, b_ in token_spans(text):
        t = text[a_:b_]
        if is_cluster_char(t[0]):
            out.append(t)
        else:
            t = re.sub(r"[^a-z0-9]", "", unidecode(t).lower())
            if t:
                out.append(t)
    return out


def proofread(L, heard):
    """Compare each screen line with what the AI heard at that moment. Returns report lines about
    words that look mistyped (ou -> you) and lines that seem to be sung differently."""
    from difflib import SequenceMatcher
    from unidecode import unidecode
    typos, differ = [], []
    hw = [(h, _norm_tokens(h["w"])) for h in heard]
    for l in L:
        lt = _norm_tokens(l["text"])
        got = [t for h, ts in hw if l["start"] - 0.4 <= (h["s"] + h["e"]) / 2 <= l["end"] + 0.4 for t in ts]
        if len(lt) < 2 or len(got) < 2:
            continue                                         # too little to judge
        sm = SequenceMatcher(None, lt, got, autojunk=False)
        ratio = sm.ratio()
        for op, i1, i2, j1, j2 in sm.get_opcodes():
            if op != "replace" or (i2 - i1) > 2 or (j2 - j1) > 2:
                continue
            a_, b_ = " ".join(lt[i1:i2]), " ".join(got[j1:j2])
            if is_cluster_char(a_[0]):
                # Chinese etc.: only when it SOUNDS different (the listening AI mixes up same-sound characters)
                try:
                    from pypinyin import lazy_pinyin
                    if lazy_pinyin(a_.replace(" ", "")) == lazy_pinyin(b_.replace(" ", "")):
                        continue
                except Exception:
                    pass
                close = len(a_.replace(" ", "")) == len(b_.replace(" ", ""))
            else:
                close = SequenceMatcher(None, a_, b_).ratio() >= 0.6 and a_ != b_
            if close and ratio >= 0.5:
                typos.append((l["start"], a_, b_, l["text"]))
        if ratio < 0.35 and len(got) >= 3:
            heard_txt = " ".join(h["w"] for h, _ in hw if l["start"] - 0.4 <= (h["s"] + h["e"]) / 2 <= l["end"] + 0.4)
            differ.append((l["start"], l["text"], heard_txt))
    rep = []
    if typos:
        rep.append("🔍 POSSIBLE TYPOS IN THE LYRICS (the AI heard a very similar word — check the .txt):")
        rep += [f"   at {mmss(t)}  lyrics: {a_!r}  →  heard: {b_!r}    ({txt[:40]})" for t, a_, b_, txt in typos[:25]]
    if differ:
        rep.append("🔍 LINES THAT MAY BE SUNG DIFFERENTLY (the AI heard other words — listen and compare):")
        rep += [f"   at {mmss(t)}  lyrics: {txt[:40]!r}\n              heard:  {h[:40]!r}" for t, txt, h in differ[:15]]
    if not rep:
        rep.append("🔍 Lyrics check: the words match what the AI heard.")
    return rep


EN_WORDS = set("""i you me my your we our they the a an and or but to of in on at for with is are was were be
been am i'm you're we're it's don't can't won't ain't not no yes yeah oh love baby heart night know like just
so this that what when where why how all if do did got get go gonna wanna feel want need never ever always
up down out back time say said let make made take one now then there here she he her him his it them""".split())
MS_WORDS = set("""aku ku kau engkau dia kita kami mereka yang dan di ke dari untuk dengan ini itu tak tidak takkan
bukan apa siapa mana bila kenapa mengapa hati cinta sayang rindu kasih ada akan sudah dah telah lagi masih
pun juga saja sahaja hanya semua bagai seperti dalam pada oleh kerana karena jika kalau walau tapi tetapi
mu nya lah kah tu ni nak mahu mau boleh bisa jangan biar sampai hingga sekarang dulu lama baru""".split())


def lyric_lang(text):
    """'ja' / 'zh' / 'en' / 'ms' / None for a piece of lyrics."""
    if KANA_RE.search(text):
        return "ja"
    if HAN_RE.search(text):
        return "zh"
    ws = [w.lower().replace("’", "'") for w in re.findall(r"[A-Za-z][A-Za-z'’]*", text)]
    en, ms = sum(w in EN_WORDS for w in ws), sum(w in MS_WORDS for w in ws)
    if en >= 2 and en > ms * 1.5:
        return "en"
    if ms >= 2 and ms > en * 1.5:
        return "ms"
    return None


HEARD_GROUP = {"en": "en", "ms": "ms", "id": "ms", "jw": "ms", "su": "ms", "zh": "zh", "yue": "zh", "ja": "ja"}
LANG_NAME = {"en": "ENGLISH", "ms": "MALAY", "zh": "CHINESE", "ja": "JAPANESE"}


def language_check(L, work, min_prob=0.6):
    """Part by part: the language the singer sings vs the language of the lyrics there. A part sung in
    English with Malay lyrics (a translated verse, another version of the song) is found here."""
    import wave
    import numpy as np
    import whisper
    m = get_listener()
    with wave.open(str(work / "vocals16k.wav")) as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    groups, cur = [], []
    for l in L:
        if cur and l["end"] - cur[0]["start"] > 8:
            groups.append(cur)
            cur = []
        cur.append(l)
    if cur:
        groups.append(cur)
    step("Checking which language is sung in each part")
    rep = []
    for g in groups:
        text = " ".join(l["text"] for l in g)
        ll = lyric_lang(text)
        if not ll:
            continue
        a, b = g[0]["start"], g[-1]["end"]
        seg = x[int(max(0, a) * sr):int(b * sr)]
        if len(seg) < sr * 4 or len(re.sub(r"\s", "", text)) < 8:
            continue                     # a short echo or ad-lib is too little to tell the language from
                                         # (SARAH SUHAIRI: a 2 s "Siapa-siapa" at the end taken for Chinese)
        mel = whisper.log_mel_spectrogram(whisper.pad_or_trim(seg), m.dims.n_mels).to(m.device)
        _, probs = m.detect_language(mel)
        grp = {}
        for k, p in probs.items():
            if k in HEARD_GROUP:
                grp[HEARD_GROUP[k]] = grp.get(HEARD_GROUP[k], 0) + p
        heard, p = max(grp.items(), key=lambda kv: kv[1]) if grp else (None, 0)
        if heard and heard != ll and p >= min_prob:
            said = ""
            try:
                r = m.transcribe(seg, language=heard if heard != "zh" else None, fp16=False, temperature=0.0,
                                 condition_on_previous_text=False)
                said = " ".join(s["text"].strip() for s in r.get("segments", []))
            except Exception:
                pass
            rep.append(f"   {mmss(a)}–{mmss(b)}: sung in {LANG_NAME[heard]} ({p:.0%} sure), lyrics are {LANG_NAME[ll]}")
            rep.append(f"      lyrics: {text[:90]}")
            if said:
                rep.append(f"      heard:  {said[:90]}")
    if rep:
        rep.insert(0, "❌ PART OF THE SONG IS SUNG IN ANOTHER LANGUAGE THAN THE LYRICS — replace these rows in the "
                      ".txt with what is sung, then run again:")
    return rep


def match_near_fast(mine, old_t, heard, scale=10.0, gap=0.3, max_shift=30.0):
    """Same result as match_near, much faster: only places where a lyric key and a heard key are equal
    and close in time are considered (a weighted longest-chain search instead of a full table)."""
    import bisect
    by_key = {}
    for b, h in enumerate(heard):
        by_key.setdefault(h[0], []).append((h[1], b))
    for v in by_key.values():
        v.sort()
    pairs = []                                           # (a, b, weight)
    for a, (k, *_r) in enumerate(mine):
        lst = by_key.get(k)
        if not lst:
            continue
        oa = old_t[a]
        lo = bisect.bisect_left(lst, (oa - max_shift, -1))
        hi = bisect.bisect_right(lst, (oa + max_shift, 1 << 30))
        for t, b in lst[lo:hi]:
            w = 2.0 - abs(t - oa) / scale + 2 * gap
            if w > 0:
                pairs.append((a, b, w))
    if not pairs:
        return []
    pairs.sort(key=lambda p: (p[0], -p[1]))
    m = len(heard)
    tree_v = [0.0] * (m + 1)                             # Fenwick tree: best chain ending at b' <= i
    tree_i = [-1] * (m + 1)
    best, parent = [0.0] * len(pairs), [-1] * len(pairs)
    for pi, (a, b, w) in enumerate(pairs):
        i, v, vi = b, 0.0, -1                            # prefix max over b' < b  (positions 1..b)
        while i > 0:
            if tree_v[i] > v:
                v, vi = tree_v[i], tree_i[i]
            i -= i & -i
        best[pi], parent[pi] = v + w, vi
        i = b + 1
        while i <= m:
            if best[pi] > tree_v[i]:
                tree_v[i], tree_i[i] = best[pi], pi
            i += i & -i
    pi = max(range(len(pairs)), key=lambda k: best[k])
    chain = []
    while pi != -1:
        chain.append((pairs[pi][0], pairs[pi][1]))
        pi = parent[pi]
    chain.reverse()
    keep = []
    for k, (x, y) in enumerate(chain):                   # only runs of 2+ in a row
        prev_ok = k > 0 and chain[k - 1] == (x - 1, y - 1)
        next_ok = k + 1 < len(chain) and chain[k + 1] == (x + 1, y + 1)
        if prev_ok or next_ok:
            keep.append((x, y))
    return keep


def match_near(mine, old_t, heard, scale=10.0, gap=0.3, max_shift=30.0):
    """Pair lyric words with heard words, in order. Unlike a plain text match, a pair also costs its time
    distance, so a chorus that repeats is matched to the repeat NEAR where the timing AI put it, not to
    another repeat 40 s away. Only runs of 2+ matching words in a row are returned (one word alone could
    be chance). Returns [(lyric index, heard index)]."""
    import numpy as np
    n, m = len(mine), len(heard)
    S = np.zeros((n + 1, m + 1))
    S[1:, 0] = -gap * np.arange(1, n + 1)
    S[0, 1:] = -gap * np.arange(1, m + 1)
    for a_ in range(1, n + 1):
        ta, oa = mine[a_ - 1][0], old_t[a_ - 1]
        for b_ in range(1, m + 1):
            best = max(S[a_ - 1, b_] - gap, S[a_, b_ - 1] - gap)
            if ta == heard[b_ - 1][0]:
                d = abs(heard[b_ - 1][1] - oa)
                if d <= max_shift:
                    best = max(best, S[a_ - 1, b_ - 1] + 2.0 - d / scale)
            S[a_, b_] = best
    pairs, a_, b_ = [], n, m
    while a_ > 0 and b_ > 0:
        ta, oa = mine[a_ - 1][0], old_t[a_ - 1]
        if ta == heard[b_ - 1][0] and abs(heard[b_ - 1][1] - oa) <= max_shift and \
                abs(S[a_, b_] - (S[a_ - 1, b_ - 1] + 2.0 - abs(heard[b_ - 1][1] - oa) / scale)) < 1e-9:
            pairs.append((a_ - 1, b_ - 1))
            a_, b_ = a_ - 1, b_ - 1
        elif abs(S[a_, b_] - (S[a_ - 1, b_] - gap)) < 1e-9:
            a_ -= 1
        else:
            b_ -= 1
    pairs.reverse()
    keep = []
    for k, (x, y) in enumerate(pairs):                      # only runs of 2+ words in a row
        prev_ok = k > 0 and pairs[k - 1] == (x - 1, y - 1)
        next_ok = k + 1 < len(pairs) and pairs[k + 1] == (x + 1, y + 1)
        if prev_ok or next_ok:
            keep.append((x, y))
    return keep


_HEARD = {}


def heard_piece(work, piece, at, lang):
    """The listening AI's result for one short piece of the singing, saved in the song's work folder so a
    re-run of the same song doesn't listen again."""
    f = work / "heard_pieces.json"
    if f not in _HEARD:
        try:
            _HEARD[f] = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            _HEARD[f] = {}
    key = f"{at:.2f}|{len(piece)}|{lang}|{os.environ.get('RACE_LISTENER', 'medium')}"
    if key not in _HEARD[f]:
        r = get_listener().transcribe(piece, language=lang, fp16=False, temperature=0.0, word_timestamps=True,
                                      condition_on_previous_text=False)
        _HEARD[f][key] = {"segments": [{"compression_ratio": s.get("compression_ratio", 1),
                                        "words": [{"word": w["word"], "start": float(w["start"]), "end": float(w["end"])}
                                                  for w in s.get("words", [])]} for s in r.get("segments", [])]}
        f.write_text(json.dumps(_HEARD[f], ensure_ascii=False), encoding="utf-8")
    return _HEARD[f][key]


def retime_by_listening(L, work, lang, weak=0.25, log=print):
    """Where the timing AI was unsure (low scores), the listening AI listens again. Words it clearly
    hears at another moment (2+ lyric words in a row, e.g. "ain't gonna stop") pull those lyrics to
    where they are really sung; the lines around them are stretched or squeezed to fit.
    Returns (lines, report lines)."""
    import copy
    import wave
    import numpy as np
    from difflib import SequenceMatcher
    if not L:
        return L, []
    bad = [l["score"] < weak for l in L]
    # stretches of unsure lines, bounded by the sure lines around them
    spans, i = [], 0
    while i < len(L):
        if not bad[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(L) and (bad[j + 1] or (j + 2 < len(L) and bad[j + 2])):
            j += 1
        if j - i + 1 >= 2:
            spans.append((i, j))
        i = j + 1
    if not spans:
        return L, []
    with wave.open(str(work / "vocals16k.wav")) as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    dur = len(x) / sr
    L = copy.deepcopy(L)
    rep = []
    for i, j in spans:
        lo = L[i - 1]["words"][-1]["end"] if i > 0 else 0.0
        hi = L[j + 1]["words"][0]["start"] if j + 1 < len(L) else dur
        if hi - lo < 2:
            continue
        seg = x[int(lo * sr):int(hi * sr)]
        text = " ".join(l["text"] for l in L[i:j + 1])
        ll = lyric_lang(text) or lang
        log(f"  listening again at {mmss(lo)}–{mmss(hi)} (timing unsure there)…")
        mine = []                                          # (token, line, word) for the unsure lines
        for li in range(i, j + 1):
            for wi, wd in enumerate(L[li]["words"]):
                for t in _norm_tokens(wd["text"]):
                    mine.append((t, li, wi))
        if len(mine) < 2:
            continue
        # Listen twice: in English and in the song's own language. Left to guess the language itself,
        # the listening AI took Japanese singing for Korean and heard nothing; songs also switch
        # between Malay/Japanese and English parts.
        passes = []
        for lg in ("en", ll if ll in ("ms", "ja", "zh", "ko", "th", "id") else lang):
            if lg not in passes:
                passes.append(lg)
        by_word = {}                                       # (line, word) -> new start time
        heard_n = 0
        for lg in passes:
            heard, last_t = [], -1.0
            try:
                # short pieces: on long repetitive parts ("blah blah blah") it gets stuck in a loop
                for c0 in np.arange(0.0, max(hi - lo - 1.0, 0.1), 8.0):
                    piece = seg[int(c0 * sr):int((c0 + 10.0) * sr)]
                    if len(piece) < sr:
                        break
                    r = heard_piece(work, piece, lo + c0, lg)
                    for sg in r.get("segments", []):
                        # The AI sometimes gets stuck ("la la la…", "WOMWOMWOM…") in the same piece where it
                        # heard real words, so throw out only the stuck words, not the whole piece. Junk that
                        # remains can't hurt: only lyric words heard in a row are used.
                        prev_tok, run = None, 0
                        for wd in sg.get("words", []):
                            t0_ = lo + c0 + float(wd["start"])
                            if t0_ <= last_t:                  # already heard in the overlap
                                continue
                            raw_w = wd.get("word", "").strip()
                            if len(raw_w) > 18 or re.search(r"(.{1,4})\1{3,}", raw_w.lower()):
                                continue                       # one endless "word"
                            toks = _norm_tokens(raw_w)
                            run = run + 1 if toks and toks == prev_tok else 0
                            prev_tok = toks
                            if run >= 3:                       # the same word over and over
                                continue
                            last_t = t0_
                            for t in toks:
                                heard.append((t, t0_, lo + c0 + float(wd["end"])))
            except Exception as ex:
                log(f"  (could not listen: {ex})")
                continue
            heard_n += len(heard)
            if len(heard) < 2:
                continue
            old_t = [L[li]["words"][wi]["start"] for _, li, wi in mine]
            pairs = match_near(mine, old_t, heard)
            for a_, b_ in pairs:
                _, li, wi = mine[a_]
                by_word.setdefault((li, wi), heard[b_][1])
        anchors = sorted((L[li]["words"][wi]["start"], t) for (li, wi), t in by_word.items())
        if os.environ.get("RACE_DEBUG"):
            log(f"    heard {heard_n} words; lyrics: {' '.join(m[0] for m in mine)}")
            log(f"    matches: {[(round(a_, 1), round(float(b_), 1)) for a_, b_ in anchors]}")
        if len(anchors) < 2:
            continue
        offs = [abs(a_ - b_) for a_, b_ in anchors]
        if sum(o > 0.8 for o in offs) < 2:
            continue                                       # already in the right place
        moved = max(offs)                                  # (words already right stay where they are)
        # a smooth, never-backwards mapping from old to new times, fixed at the sure lines around
        anchors.sort()
        pts = [(lo, lo)]
        for a_, b_ in anchors:
            if a_ > pts[-1][0] and b_ > pts[-1][1]:
                pts.append((a_, b_))
        if len(pts) < 3:
            continue
        if j + 1 < len(L):
            pts.append((max(hi, pts[-1][0] + 0.01), max(hi, pts[-1][1] + 0.01)))
        else:
            # the song's last lines: after the last word heard, keep that same shift (don't stretch the
            # last lines out to the end of the video)
            sh = pts[-1][1] - pts[-1][0]
            end_old = max(wd["end"] for l in L[i:j + 1] for wd in l["words"]) + 0.01
            pts.append((max(end_old, pts[-1][0] + 0.01), min(dur, max(end_old + sh, pts[-1][1] + 0.01))))
        ox, nx = [p[0] for p in pts], [p[1] for p in pts]
        for li in range(i, j + 1):
            for wd in L[li]["words"]:
                wd["start"] = float(np.interp(wd["start"], ox, nx))
                wd["end"] = max(wd["start"] + 0.05, float(np.interp(wd["end"], ox, nx)))
            L[li]["start"], L[li]["end"] = L[li]["words"][0]["start"], L[li]["words"][-1]["end"]
        rep.append(f"✎ Re-timed {j - i + 1} line(s) at {mmss(L[i]['start'])}–{mmss(L[j]['end'])} from what the AI "
                   f"heard (they were about {moved:.0f}s off): {L[i]['text'][:30]} … {L[j]['text'][:30]}")
    return L, rep


def known_words(extra_dirs=()):
    """Every word in the team's finished lyric files (hand-made .kas on the Desktop and in the
    ProjectRace 'checked lyrics' folder), with how often it appears. Built once, then saved."""
    from collections import Counter
    dirs = [Path.home() / "Desktop", HERE / "checked lyrics", *map(Path, extra_dirs)]
    files = []
    for d in dirs:
        if d.exists():
            files += list(d.rglob("*.kas"))
            # lyrics files named like the handbook: "Singer - Song - Language.txt"
            files += [p for p in d.rglob("*.txt") if NAME_RE.fullmatch(p.stem.strip()) and "ProjectRace" not in str(p)]
    sig = f"{len(files)}|{max((p.stat().st_mtime for p in files), default=0):.0f}"
    cache = HERE / "work" / "known_words.json"
    if cache.exists():
        try:
            c = json.loads(cache.read_text(encoding="utf-8"))
            if c.get("sig") == sig:
                return Counter(c["words"])
        except Exception:
            pass
    cnt = Counter()
    for p in files:
        try:
            if p.suffix == ".kas":
                d = json.loads(p.read_text(encoding="utf-8-sig"))
                if "project_race" in d:                     # only lyrics a person finished
                    continue
                text = " ".join(e.get("words", "") or " " for r in d["lyrics"][0]["rows"]
                                for e in r["lyric"]["element"])
            else:
                text = p.read_text(encoding="utf-8-sig")
        except Exception:
            continue
        cnt.update(w.lower() for w in re.findall(r"[A-Za-z][A-Za-z'’]*", text.replace("’", "'")))
    (HERE / "work").mkdir(exist_ok=True)
    cache.write_text(json.dumps({"sig": sig, "words": cnt}, ensure_ascii=False), encoding="utf-8")
    return cnt


_NAMES = None


def name_words():
    """Words the team's finished lyrics write with a capital letter in the middle of a line more often
    than in small letters (God, Tuhan, Christmas, Santa): names, which don't start a new screen line.
    Returns {word: (capital count, small count)}."""
    global _NAMES
    if _NAMES is not None:
        return _NAMES
    cache = HERE / "work" / "name_words.json"
    files = [p for d in (Path.home() / "Desktop", HERE / "checked lyrics") if d.exists() for p in d.rglob("*.kas")]
    sig = f"{len(files)}|{max((p.stat().st_mtime for p in files), default=0):.0f}"
    try:
        c = json.loads(cache.read_text(encoding="utf-8"))
        if c.get("sig") == sig:
            _NAMES = {k: tuple(v) for k, v in c["words"].items()}
            return _NAMES
    except Exception:
        pass
    cnt = {}
    for p in files:
        try:
            d = json.loads(p.read_text(encoding="utf-8-sig"))
            if "project_race" in d:
                continue
            for r in d["lyrics"][0]["rows"]:
                t = "".join(e.get("words", e.get("string", "")) or "" for e in r["lyric"]["element"])
                for w in re.findall(r"[A-Za-z][A-Za-z'’]*", t)[1:]:
                    lw = w.lower()
                    a_, b_ = cnt.get(lw, (0, 0))
                    cnt[lw] = (a_ + 1, b_) if w[0].isupper() else (a_, b_ + 1)
        except Exception:
            continue
    try:
        (HERE / "work").mkdir(exist_ok=True)
        cache.write_text(json.dumps({"sig": sig, "words": cnt}), encoding="utf-8")
    except Exception:
        pass
    _NAMES = cnt
    return cnt


def _edits1(w):
    letters = "abcdefghijklmnopqrstuvwxyz'"
    sp = [(w[:i], w[i:]) for i in range(len(w) + 1)]
    return ({a + b[1:] for a, b in sp if b} | {a + b[1] + b[0] + b[2:] for a, b in sp if len(b) > 1} |
            {a + c + b[1:] for a, b in sp if b for c in letters} | {a + c + b for a, b in sp for c in letters})


def spell_check(lines, own_file=None):
    """Words in this song's lyrics that the team never used, but that are one letter away from a word
    they use a lot (ou -> you, teh -> the). Returns report lines."""
    from collections import Counter
    known = Counter(known_words())
    song = re.findall(r"[A-Za-z][A-Za-z'’]*", " ".join(lines).replace("’", "'"))
    here = Counter(w.lower() for w in song)
    if own_file:                                   # this song's own file mustn't vouch for its own typos
        try:
            known.subtract(Counter(w.lower() for w in re.findall(r"[A-Za-z][A-Za-z'’]*",
                                                               Path(own_file).read_text(encoding="utf-8-sig").replace("’", "'"))))
        except Exception:
            pass
    if sum(v for v in known.values() if v > 0) < 2000:
        return []
    seen, hits = set(), []
    for w in song:
        lw = w.lower()
        if lw in seen or known.get(lw, 0) > 0 or len(lw) < 2 or len(lw) > 15 or here[lw] > 1:
            continue
        seen.add(lw)
        cands = [(known[c], c) for c in _edits1(lw) if known.get(c, 0) >= 10]
        if cands:
            best = max(cands)[1]
            where = next((i + 1 for i, l in enumerate(lines) if re.search(rf"(?<![A-Za-z']){re.escape(w)}(?![A-Za-z'])", l)), 0)
            hits.append((where, w, best))
    if not hits:
        return ["🔍 Spelling check: no likely typos found."]
    rep = ["🔍 POSSIBLE TYPOS IN THE LYRICS .TXT (word never used in the team's lyrics, but close to a common one):"]
    rep += [f"   row {n:>3}: {w!r} → maybe {b!r}?" for n, w, b in hits[:25]]
    return rep


def fill_missing(lines, ids, al, v, work, lang, max_len=14, log=print):
    """Singing with no lyrics: listen to it. If it is a part of the song that is sung again (a
    repeated chorus), add those rows from the lyrics file; if it is new, add the words heard,
    for staff to check. A change is only kept if the song then lines up better."""
    from difflib import SequenceMatcher
    cur = al.rows(lines)
    st = judge(cur, v, max_len)
    changes, done = [], []
    roman = lambda t: "".join(u["roman"] for u in al.split(t) if not u.get("masked"))
    for _ in range(6):
        # neighbouring stretches of unmatched singing belong together (one missing section)
        regions = []
        for g0, g1 in sorted([(g0, g0 + gd) for g0, gd in st["gaps"]] + st["weak"]):
            if regions and g0 - regions[-1][1] < 2.5:
                regions[-1][1] = max(regions[-1][1], g1)
            else:
                regions.append([g0, g1])
        regions = [(a_, b_) for a_, b_ in regions
                   if b_ - a_ >= 4 and not any(abs(a_ - d_) < 1 for d_ in done)]
        if not regions:
            break
        r0, r1 = max(regions, key=lambda r: r[1] - r[0])
        done.append(r0)
        log(f"  listening to the singing at {mmss(r0)}–{mmss(r1)} (no lyrics there)…")
        try:
            heard = hear(work, r0 - 0.5, r1 + 0.5, lang)
        except Exception as ex:
            log(f"  (the listening AI could not run: {ex})")
            break
        hr = roman(" ".join(heard))
        if len(hr) < 6:
            log("  nothing clear to add there (humming, ad-libs or music)")
            continue
        # is it a part of the lyrics sung again? (the biggest run of rows found in what was heard)
        best = (0, None, 0.0)
        for i in range(len(lines)):
            blk = ""
            for j in range(i + 1, min(len(lines), i + 12) + 1):
                blk += roman(lines[j - 1])
                if len(blk) > len(hr) * 1.3 + 10:
                    break
                if len(blk) < min(len(hr) * 0.3, 40):
                    continue
                m = sum(b.size for b in SequenceMatcher(None, blk, hr, autojunk=False).get_matching_blocks())
                q = m / len(blk)
                if q >= 0.7 and m > best[0]:
                    best = (m, (i, j), q)
        if best[1]:
            i, j = best[1]
            add, add_ids = lines[i:j], [-abs(n) or 0 for n in ids[i:j]]
            desc = {"kind": "repeat", "at": r0, "of": [abs(n) for n in ids[i:j]], "match": round(best[2], 2)}
        else:
            add, add_ids = heard, [0] * len(heard)
            desc = {"kind": "heard", "at": r0, "text": heard}
        k0 = sum(1 for l in st["T"] if l["start"] < r0)
        pick = None
        for k in range(max(0, k0 - 2), min(len(lines), k0 + 2) + 1):
            nl = lines[:k] + add + lines[k:]
            try:
                r = al.rows(nl)
            except ValueError:
                continue
            s_ = judge(r, v, max_len)
            if pick is None or s_["J"] < pick[0]["J"]:
                pick = (s_, nl, ids[:k] + add_ids + ids[k:], r)
        # keep it only if the song lines up better and no row that was found before is lost now
        if pick and pick[0]["J"] < st["J"] - 2 and \
                sum(1 for x in pick[0]["lost"] if pick[2][x] != 0) <= len(st["lost"]):
            st, lines, ids, cur = pick
            changes.append(desc)
        else:
            log("  what was heard didn't line up well, so nothing was added there")
    return lines, ids, cur, changes


def unheard_rows(lines, al):
    """Lyric rows the listening AI heard NOWHERE in the whole video, in runs of 2+ rows (a verse this video
    leaves out, e.g. NIKI - Oceans & Engines: a spoken scene instead of verse 2). Only trusted when the AI
    heard most of the other rows, so a song it simply heard badly is left alone."""
    import difflib
    H = getattr(al, "heard", None)
    if not H:
        return []
    hk = [h[0] for h in H]
    # heard words that belong to the lyrics: part of three words in a row that the lyrics also have
    lk = [k for l in lines for k in anchor_keys(l)]
    tri = {tuple(lk[i:i + 3]) for i in range(len(lk) - 2)}
    in_lyrics = [False] * len(hk)
    for i in range(len(hk) - 2):
        if tuple(hk[i:i + 3]) in tri:
            in_lyrics[i] = in_lyrics[i + 1] = in_lyrics[i + 2] = True
    found = []
    for l in lines:
        ks = anchor_keys(l)
        if len(ks) < 3:
            found.append(None)                        # too short to judge
            continue
        sm = difflib.SequenceMatcher(None, ks, hk, autojunk=False)
        m = sm.find_longest_match(0, len(ks), 0, len(hk))
        found.append(m.size >= 3 or m.size >= 0.6 * len(ks))
    judged = [f for f in found if f is not None]
    if len(judged) < 8 or sum(judged) / len(judged) < 0.4:
        return []
    try:
        span = {r["row"]: (r["words"][0]["start"], r["words"][-1]["end"]) for r in al.align_window(lines)}
    except Exception:
        return []
    out, i = [], 0
    while i < len(lines):
        if found[i] is False:
            j = i
            while j < len(lines) and found[j] is not True:
                j += 1
            run = [k for k in range(i, j) if found[k] is False]
            t = [span[k] for k in range(i, j) if k in span]
            if len(run) >= 3 and t:
                # the AI must have heard OTHER words where these rows were put (talking, another verse);
                # where it heard nothing at all it may just have missed the singing: keep them then
                t0, t1 = min(a_ for a_, _ in t), max(b_ for _, b_ in t)
                there = [b for b, h in enumerate(H) if t0 <= h[1] <= t1]
                other = sum(1 for b in there if not in_lyrics[b])       # talking: not lyric word sequences
                if os.environ.get("RACE_DEBUG"):
                    print("unheard run", i + 1, j, round(t0, 1), round(t1, 1), "heard", len(there), "not-lyric", other)
                if other >= 6 and other >= 0.6 * len(there) and t1 - t0 >= 12:
                    out += list(range(i, j))
            i = j
        else:
            i += 1
    return out


def auto_fix(lines, al, v, work, lang, max_len=14, listen=False):
    """Fix the lyrics to match this video: drop rows never sung, fill singing that has no lyrics.
    Returns (lines, alignment, report lines)."""
    lines = [l for l in lines if al.split(l)]     # rows with nothing to sing can't be timed anyway
    ids = list(range(1, len(lines) + 1))          # original row numbers; copies are negative, heard = 0
    if v is None:
        return lines, al.rows(lines), []
    step("Checking the lyrics against the singing")
    # (off: NIKI showed singing can go on UNDER a spoken scene — the team kept and timed those verses)
    gone = [k for k in unheard_rows(lines, al) if not VOCALISE_RE.match(lines[k] or "")] \
        if os.environ.get("RACE_DROP_UNHEARD") == "1" else []
    pre_drop = []
    if gone and len(gone) < 0.4 * len(lines):
        pre_drop = [{"kind": "unheard", "rows": [ids[k] for k in gone]}]
        keep_ = [k for k in range(len(lines)) if k not in set(gone)]
        lines, ids = [lines[k] for k in keep_], [ids[k] for k in keep_]
    lines, ids, cur, dropped = drop_unsung(lines, ids, al, v, max_len)
    dropped = pre_drop + dropped
    added = []
    if listen:                                    # still being tested: off unless asked for
        try:
            lines, ids, cur, added = fill_missing(lines, ids, al, v, work, lang, max_len)
        except Exception as ex:
            print(f"  (missing-lyrics check skipped: {ex})")
    rep = []
    for d in dropped:
        why = "the listening AI heard them nowhere in this video (a verse this version leaves out?)" \
            if d.get("kind") == "unheard" else "not sung in this video"
        rep.append(f"✎ Left out lyric row{'s' if len(d['rows']) > 1 else ''} {short(d['rows'])} — {why}")
    for d in added:
        if d["kind"] == "repeat":
            rep.append(f"✎ Added at {mmss(d['at'])}: rows {short(d['of'])} again (sung again but missing from the lyrics file)")
        else:
            rep.append(f"⚠ ADDED AT {mmss(d['at'])} WORDS HEARD BY THE AI — not in the lyrics file, check the spelling:")
            rep += [f"     {t}" for t in d["text"][:8]]
    for r in rep:
        print("  " + r)
    return lines, cur, rep


def cross_check(rows, lines, vocals, work, device, limit=0.3, al=None):
    """Check every word twice: the lyrics are matched again by a second, independent matching (without
    the room for singing that is not in the lyrics). Where the two disagree by more than `limit` seconds,
    the word is marked "check" — those are the words worth a look; where they agree it is very likely right.
    Returns the number of words marked."""
    em2, ratio2 = get_emission(vocals, work, device, star=False)
    al2 = Aligner(em2, ratio2)
    al2.heard = None
    try:
        res2 = al2.align_window([r["text"] for r in rows])
    except Exception:
        return 0
    by = {r["row"]: r for r in res2}
    marked = 0
    # third opinion: where the listening AI clearly heard the word (runs of 3+ matching words)
    heard_t = {}
    if al is not None and getattr(al, "heard", None):
        try:
            flat, hit = al.heard_hits([r["text"] for r in rows], [dict(r, row=i) for i, r in enumerate(rows)])
            k0 = 0
            for ri, r in enumerate(rows):
                nk = len(anchor_keys(r["text"]))
                if nk == len(r["words"]):
                    for j in range(nk):
                        if k0 + j in hit:
                            heard_t[(ri, j)] = al.heard[hit[k0 + j]][1]
                k0 += nk
        except Exception:
            heard_t = {}
    for (ri, j), t in heard_t.items():
        w = rows[ri]["words"][j]
        if abs(w["start"] - t) > float(os.environ.get("RACE_XHEARD", "0.6")) and not w.get("check"):
            w["check"] = True
            marked += 1
    for ri, r in enumerate(rows):
        r2 = by.get(ri)
        if not r2 or len(r2["words"]) != len(r["words"]):
            continue
        for w, w2 in zip(r["words"], r2["words"]):
            if abs(w["start"] - w2["start"]) > limit:
                w["check"] = True
                marked += 1
    return marked


def snap_onsets(rows, work, reach=None, min_rise=None):
    """Word-by-word check against the sound itself: a word whose start is a little off the moment the
    voice starts (a sudden rise in the vocal track) is moved onto that moment. Only small moves (within
    `reach` seconds) and only clear onsets, so held notes / legato singing are left alone."""
    import wave
    import numpy as np
    reach = float(os.environ.get("RACE_SNAP_REACH", "0.12")) if reach is None else reach
    min_rise = float(os.environ.get("RACE_SNAP_RISE", "6")) if min_rise is None else min_rise
    vf = Path(work) / "vocals16k.wav"
    if not vf.exists():
        return rows
    with wave.open(str(vf)) as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
    hop = sr // 100                                       # 10 ms
    n = len(x) // hop
    if n < 10:
        return rows
    e = np.sqrt((x[:n * hop].reshape(n, hop) ** 2).mean(1)) + 1e-3
    db = 20 * np.log10(e / (np.percentile(e, 99) + 1e-3))
    # onset strength: how much louder the next 40 ms are than the 40 ms before
    k = 4
    cs = np.concatenate([[0.0], np.cumsum(db)])
    idx = np.arange(n)
    a_i, b_i = np.clip(idx - k, 0, n), np.clip(idx + k, 0, n)
    before = (cs[idx] - cs[a_i]) / np.maximum(1, idx - a_i)
    after = (cs[b_i] - cs[idx]) / np.maximum(1, b_i - idx)
    rise = after - before
    out = []
    moved = 0
    for r in rows:
        r = dict(r, words=[dict(w) for w in r["words"]])
        W_ = r["words"]
        for j, w in enumerate(W_):
            c = int(round(w["start"] * 100))
            a_, b_ = max(1, c - int(reach * 100)), min(n - 1, c + int(reach * 100))
            if b_ <= a_:
                continue
            seg = rise[a_:b_ + 1]
            m = int(np.argmax(seg))
            if seg[m] < min_rise or db[a_ + m + 3] < -35:
                continue                                   # no clear onset near: leave the word alone
            t = (a_ + m) / 100.0
            lo = W_[j - 1]["start"] + 0.05 if j else -1e9
            hi = w["end"] - 0.05
            if lo < t < hi and abs(t - w["start"]) > 0.02:
                w["start"] = t
                if j:
                    W_[j - 1]["end"] = min(W_[j - 1]["end"], t)
                moved += 1
        out.append(r)
    return out


def finish_timing(lines, offset):
    """Stretch word ends to hold through sustained notes; apply the global offset."""
    import copy
    lines = copy.deepcopy(lines)
    for li, L in enumerate(lines):
        W = L["words"]
        for w in W:
            w["start"] += offset
            w["end"] += offset
        for k, w in enumerate(W):
            if k:
                w["start"] = max(w["start"], W[k - 1]["end"])
            if k + 1 < len(W):
                nxt = W[k + 1]["start"]                 # (already moved by the offset above)
                gap = nxt - w["end"]
                w["end"] = nxt if gap < 1.0 else w["end"] + 0.3
            else:
                # the AI's end already covers a held note; the team's .kas end the last word only a little
                # after it (TXT - DREAMER: Stars 1.16 s, not 1.9 s)
                hold = float(os.environ.get("RACE_TAIL", "0.5"))   # team's last word ends ~0.1 s sooner than 0.6
                # sung straight on into the next row: the team's .kas end it right where that row starts (DEAN
                # LEWIS - HURTLESS: 42 of 82 rows, no gap), not 0.15 s before; held notes: see row_last_ends
                limit = (lines[li + 1]["words"][0]["start"] + offset) if li + 1 < len(lines) else w["end"] + hold
                w["end"] = max(w["end"], min(w["end"] + hold, limit))
            w["end"] = max(w["end"], w["start"] + 0.05)
            w["start"], w["end"] = max(0.0, w["start"]), max(0.05, w["end"])
        L["start"], L["end"] = W[0]["start"], W[-1]["end"]
        L["score"] = sum(w["score"] for w in W) / len(W)
    return lines


def row_last_ends(lines, work, off, thr=-14.0, gapmin=0.1, pad=0.1, minlen=0.15):
    """The last word of a row ends where the voice stops (a quiet stretch of >= 0.1 s, 14 dB under the loud
    singing, + 0.1 s), never later than it is now: as the team ends them by hand (DEAN LEWIS - HURTLESS
    "cold" 0.49 s, not 1.04 s; "hurtless" 0.83 s, not 1.5 s). Only very quiet counts as stopped, so soft
    singing (keshi - MISS ME) is not cut short; a row sung straight into the next keeps running into it."""
    import wave
    import numpy as np
    vf = work / "vocals16k.wav"
    if not vf.exists():
        return lines
    with wave.open(str(vf)) as w_:
        sr = w_.getframerate()
        x = np.frombuffer(w_.readframes(w_.getnframes()), dtype=np.int16).astype(np.float32)
    hop = sr // 50
    n = len(x) // hop
    if not n:
        return lines
    E = np.sqrt((x[:n * hop].reshape(n, hop) ** 2).mean(1))
    q = 20 * np.log10(E / (np.percentile(E, 95) + 1e-9) + 1e-6) < thr
    cut = 0
    for L in lines:
        if not L.get("words"):
            continue
        w = L["words"][-1]
        s, en = w["start"], w["end"]
        f = int((s + minlen - off) * 50)
        stop = None
        while 0 <= f < min(n, int((en - off) * 50)):
            if q[f]:
                g = f
                while g < n and q[g]:
                    g += 1
                if (g - f) / 50 >= gapmin:
                    stop = f
                    break
                f = g
            else:
                f += 1
        if stop is not None:
            ne = max(stop / 50 + off + pad, s + minlen)
            if ne < en - 0.02:
                w["end"] = ne
                L["end"] = ne
                cut += 1
    if cut:
        print(f"  {cut} row end(s) where the voice stops")
    return lines


def ease_short_lines(lines, min_line=0.8, per_word=0.22):
    """Lines the AI could not really place (backing vocals, "Ooooh", quick ad-libs) came out squeezed into a
    tenth of a second: in 卡拉字幕精灵 the wipe then seems not to move at all (ADÉLA - SUPERSCAR "Ooooh"
    0.12 s). Such a line gets a sensible length: first from the free time before it, then after it, then a
    little of the previous line's held last word; its words keep their order and proportions."""
    import copy
    lines = copy.deepcopy(lines)
    fixed = 0
    for i, L in enumerate(lines):
        W = L.get("words") or []
        if not W:
            continue
        s0, e0 = W[0]["start"], W[-1]["end"]
        d = e0 - s0
        n = len(W)
        want = max(min_line, per_word * n)
        if d >= 0.5 and d / n >= 0.12:
            continue                                   # a normal line
        need = want - d
        prev = lines[i - 1]["words"] if i and lines[i - 1].get("words") else None
        nxt = lines[i + 1]["words"][0]["start"] if i + 1 < len(lines) and lines[i + 1].get("words") else e0 + 5.0
        lo = (prev[-1]["end"] + 0.05) if prev else 0.0
        # the start the AI heard is kept where it can be: the line first runs on into free time after it,
        # then starts earlier only into free time before it (never taken from a neighbour line: quick
        # shouted words like "Stop / Pose / Drop" would then come too early)
        e = e0 + max(0.0, min(need, nxt - 0.05 - e0))
        need -= e - e0
        s = min(s0, max(lo, s0 - max(0.0, need)))
        if e - s <= d + 0.05:
            continue
        k = (e - s) / max(d, 1e-3)
        for w in W:
            w["start"] = s + (w["start"] - s0) * k if d > 1e-3 else s + (e - s) * W.index(w) / n
            w["end"] = s + (w["end"] - s0) * k if d > 1e-3 else s + (e - s) * (W.index(w) + 1) / n
        L["start"], L["end"] = W[0]["start"], W[-1]["end"]
        fixed += 1
    if fixed:
        print(f"  {fixed} squeezed line(s) (backing vocals, ad-libs) given time to sing")
    return lines


def voice_ends(lines, work, off, thr=-8.0, gapmin=0.15, pad=0.1, minlen=0.15):
    """End each word where the singer's voice drops away, as the team does by hand (CINTANYA AKU:
    the team leave a natural gap after a held word; AYRA STARR "baby", "insanity": the last word of a
    line stopped with the voice, not 0.5-1 s later).  Measured on 16 hand-timed songs: word ends within
    0.3 s 87% -> 90%, last word of a line 75% -> 83%.
    - a word followed by a quiet stretch (>= 0.15 s, 8 dB under the song's loud singing) before the next
      word ends where that quiet starts (plus 0.1 s);  short dips are still filled (no gap after every word)
    - the last word of a line is only ever shortened, to the first such quiet stretch after the AI's end"""
    import wave
    import numpy as np
    vf = work / "vocals16k.wav"
    if not vf.exists():
        return lines
    with wave.open(str(vf)) as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
    hop = sr // 50
    n = len(x) // hop
    if not n:
        return lines
    E = np.sqrt((x[:n * hop].reshape(n, hop) ** 2).mean(1))
    q = 20 * np.log10(E / (np.percentile(E, 95) + 1e-9) + 1e-6) < thr
    W = [(li, k) for li, L in enumerate(lines) for k in range(len(L["words"]))]
    for i, (li, k) in enumerate(W):
        w = lines[li]["words"][k]
        s, en = w["start"], w["end"]
        last = k + 1 == len(lines[li]["words"])
        if not last:
            nxt = lines[li]["words"][k + 1]["start"]
            f = min(n - 1, int((nxt - off - 0.04) * 50))
            g = f
            lim = int((s - off + minlen) * 50)
            while g > lim and q[g]:
                g -= 1
            if (f - g) / 50 >= gapmin:
                w["end"] = max(min((g + 1) / 50 + off + pad, nxt), s + minlen)
        else:
            f = int((max(s + minlen, en - 0.5) - off) * 50)
            stop = None
            while 0 <= f < min(n, int((en - off) * 50) + 1):
                if q[f]:
                    g = f
                    while g < n and q[g]:
                        g += 1
                    if (g - f) / 50 >= gapmin:
                        stop = f
                        break
                    f = g
                else:
                    f += 1
            if stop is not None:
                ne = stop / 50 + off + pad
                if ne < en:
                    w["end"] = max(ne, s + minlen)
    for L in lines:
        if L["words"]:
            L["end"] = L["words"][-1]["end"]
    return lines


PUNCT_CJK = "，。！？、；：…～·「」『』“”"
TRIM = " ,.!?;:…~-—–，。！？、；：～·\"'“”「」『』"


def is_cjk(ch):
    return _in(ch, WIDE_RANGES)


def line_len(words):
    txt = "".join(w["text"] for w in words).strip()
    return sum(1.0 if is_cjk(c) else 0.5 for c in txt if not c.isspace() and not is_mark(c)) + 0.5 * txt.count(" ")


# a line never ends on these (the team's lines: not "So for the / holidays", "Then the / rain came")
FUNC_WORDS = set("""the a an my your his her our their its to of in on at for with from by into and but or nor so as
than that this these those is am are was were be been if when while 'cause cause i'm you're we're they're
i'll you'll we'll gonna wanna gotta
dan yang di ke dari untuk dengan pada ini itu akan tak tidak se si sang para bagi oleh atau tapi
namun kerna kerana karena bila jika kalau""".split())
# a new phrase starts with these: a good place for a line break ("I love you / at your worst")
PHRASE_START = set("""at in on for to with when and but or so if 'cause cause because like from into than while
till until as where what how why that who
dengan untuk dan yang tapi bila kerana karena di ke dari pada walau namun jika kalau agar supaya""".split())


def split_best(ws, max_len, glued, first_word, i_form, P):
    """Split one piece of singing into screen lines of at most max_len, choosing all the breaks together:
    a long pause, a comma or full stop, a capital letter or a lyric-row start make a good break; right
    after "the / my / to / dan / yang" is a bad one; one-word lines are avoided."""
    n = len(ws)
    if n <= 1 or line_len(ws) <= max_len:
        return [ws]
    a_gap, b_com, c_cap, d_row = P.get("gap", 2.0), P.get("comma", 0.8), P.get("cap", 0.4), P.get("row", 0.5)
    e_fun, k_line, s_short = P.get("func", 1.2), P.get("line", 0.6), P.get("short", 0.8)

    def brk(i):                                       # how good a break before word i is (higher = better)
        prev, w = ws[i - 1], ws[i]
        sc = a_gap * max(0.0, w["start"] - prev["end"])
        if re.search(r"[,;:.!?，。！？、]\s*$", prev["text"]):
            sc += b_com
        fw = first_word(w["text"])
        if fw and fw[0].isupper() and not i_form.match(fw):
            sc += c_cap
        if w.get("row_start"):
            sc += d_row
        pw = re.findall(r"[A-Za-z][A-Za-z'’]*", prev["text"].lower())
        if pw and pw[-1] in FUNC_WORDS and not re.search(r"[,;:.!?]\s*$", prev["text"]):
            sc -= e_fun
        if fw and fw.lower() in PHRASE_START:
            sc += P.get("phrase", 0.5)
        return sc

    INF = float("inf")
    best = [INF] * (n + 1)
    back = [0] * (n + 1)
    best[0] = 0.0
    for j in range(1, n + 1):
        for i in range(j - 1, -1, -1):
            seg = ws[i:j]
            ln = line_len(seg)
            if ln > max_len and j - i > 1:
                break
            if i > 0 and glued(ws[i - 1], ws[i]):
                continue
            if best[i] == INF:
                continue
            cost = best[i] + k_line - (brk(i) if i > 0 else 0.0)
            if j - i == 1 and ln < 4:
                cost += s_short
            if cost < best[j]:
                best[j], back[j] = cost, i
    if best[n] == INF:
        return [ws]
    cuts, j = [], n
    while j > 0:
        cuts.append((back[j], j))
        j = back[j]
    return [ws[a:b] for a, b in reversed(cuts)]


def regroup(lines, max_len):
    """Re-break the lyrics into screen lines using the singer's pauses (lyrics can be pasted in any layout)."""
    flat = []
    for L in lines:
        # Thai is written without spaces inside a phrase: find where its words start, so a screen line
        # never breaks in the middle of a word (or between a letter and its vowel / tone mark)
        th_start = None
        if any(THAI_RE.search(w["text"]) for w in L["words"]):
            row = "".join(w["text"] for w in L["words"])
            th_start, o = set(), 0
            for part in thai_words(row):
                th_start.add(o)
                o += len(part)
        o_ = 0
        for k, w in enumerate(L["words"]):
            w = dict(w)
            w["th_inside"] = th_start is not None and k > 0 and o_ not in th_start
            o_ += len(w["text"])
            t = w["text"]
            for p in PUNCT_CJK:
                t = t.replace(p, " ")
            # brackets around ad-libs get split across screen lines, so drop them
            t = re.sub(r"[()（）\[\]【】]", " ", t)
            w["text"] = re.sub(r"\s+", " ", t)
            w["row_start"] = k == 0
            # keep a space between the last word of one lyric row and the first word of the next,
            # otherwise rows that end up on the same screen line are glued ("la laPick it")
            if k == 0 and flat and not flat[-1]["text"].endswith(" "):
                flat[-1]["text"] += " "
            flat.append(w)
    out, cur = [], []

    def close(ws):
        if not ws:
            return
        ws = [dict(w) for w in ws]
        ws[0]["text"] = ws[0]["text"].lstrip(TRIM) or ws[0]["text"]
        ws[-1]["text"] = ws[-1]["text"].rstrip(TRIM) or ws[-1]["text"].strip()
        # a space between two CJK words is only kept if the source had one
        out.append({"text": "".join(w["text"] for w in ws).strip(), "words": ws})

    def glued(a_, b_):
        """Two parts of one word (dicorong-corong, b-b-blah): never put a line break between them."""
        ta, tb = a_["text"], b_["text"]
        if b_.get("th_inside") and ta and THAI_RE.search(ta[-1:]):
            return True        # Thai: inside one word
        if not ta or not tb or ta[-1].isspace() or tb[0].isspace():
            return False
        la, fb = ta.rstrip()[-1:] or " ", tb[0]
        if not (la.isalnum() or la in "-'’*" or is_mark(la)) or not (fb.isalnum() or fb in "-'’*" or is_mark(fb)):
            return False       # a quote or comma between them: two words (like, "Hey)
        if HANGUL_RE.match(la) and HANGUL_RE.match(fb):
            return True        # Korean is written with spaces between words: 어두웠던 never becomes 어두웠 / 던
        return not (is_cluster_char(la) or is_cluster_char(fb))

    # A word with a capital letter starts a new screen line ("I love you / My friend is you"), except
    # I / I'm / I'll, ALL-CAPS words, names next to names (Hong Kong) and names this song never writes
    # in small letters (God, Arabella) — as in the team's finished lyrics.
    all_w = re.findall(r"[A-Za-z][A-Za-z'’]*", " ".join(w["text"] for w in flat))
    lower_seen = {x.lower() for x in all_w if x[0].islower()}
    try:
        common = known_words()
    except Exception:
        common = {}
    try:
        names = name_words()
    except Exception:
        names = {}
    i_form = re.compile(r"I(['’](m|ll|ve|d|ma))?$")

    def first_word(t):
        m_ = re.match(r"\s*[\"'“‘(]*([A-Za-z][A-Za-z'’]*)", t)
        return m_.group(1) if m_ else ""

    def cap_break(prev, w):
        word = first_word(w["text"])
        if not word or not word[0].isupper() or i_form.match(word) or (len(word) > 1 and word.isupper()):
            return False
        if w.get("row_start"):
            return True
        pw = re.findall(r"[A-Za-z][A-Za-z'’]*", prev["text"])
        if pw and pw[-1][0].isupper() and not i_form.match(pw[-1]):
            return False                               # Hong Kong, Monster High
        lw = word.lower()
        cap_n, low_n = names.get(lw, (0, 0))
        if cap_n + low_n >= 2:                         # the team's lyrics show how this word is written
            return not (cap_n > low_n)                 # God, Tuhan, Christmas: a name; hey, baby, home: break
        if lw not in lower_seen and common.get(lw, 0) < 30:
            return False                               # an unknown name in this song (Arabella)
        return True

    if os.environ.get("RG_DP", "0") == "1":      # (tested: no better than the pause-based split below)
        # pieces that must end a line: a capital letter (cap_break) or a long pause; inside a piece the best
        # set of line breaks is chosen at once (pauses, commas, capitals; never right after "the / my / to")
        P = {k: float(v) for k, v in (x.split("=") for x in os.environ.get("RG_P", "").split(",") if x)}
        G_HARD = P.get("hard", 1.5)
        pieces, cur = [], []
        for w in flat:
            if cur and not glued(cur[-1], w) and \
                    (cap_break(cur[-1], w) or w["start"] - cur[-1]["end"] >= G_HARD):
                pieces.append(cur)
                cur = []
            cur.append(w)
        if cur:
            pieces.append(cur)
        for pc in pieces:
            for seg in split_best(pc, max_len, glued, first_word, i_form, P):
                close(seg)
        return out

    for w in flat:
        if cur:
            gap = w["start"] - cur[-1]["end"]
            n = len(cur)
            if not glued(cur[-1], w) and cap_break(cur[-1], w):
                close(cur)
                cur = []
            elif not glued(cur[-1], w) and \
                    (gap >= 2.0 or (n >= 2 and (gap >= 0.7 or (w["row_start"] and gap >= 0.3)))):
                close(cur)
                cur = []
        cur.append(w)
        if line_len(cur) > max_len and len(cur) > 1:
            # split at the biggest pause in the back two-thirds of the line (never inside a word)
            lo = max(1, len(cur) // 3)
            ok = [i for i in range(lo, len(cur)) if not glued(cur[i - 1], cur[i])] or \
                 [i for i in range(1, len(cur)) if not glued(cur[i - 1], cur[i])]
            if ok:
                # the biggest pause, but a comma / full stop in the lyrics or a capital letter is where a
                # person splits ("Lay there, back of my mind, he stay there" -> not "back of my / mind")
                def split_score(i):
                    sc = (cur[i]["start"] - cur[i - 1]["end"]) + (0.25 if cur[i]["row_start"] else 0)
                    if re.search(r"[,;:.!?，。！？、]\s*$", cur[i - 1]["text"]):
                        sc += 0.6
                    fw = first_word(cur[i]["text"])
                    if fw and fw[0].isupper() and not i_form.match(fw):
                        sc += 0.3
                    pw = re.findall(r"[A-Za-z][A-Za-z'’]*", cur[i - 1]["text"].lower())
                    if pw and pw[-1] in FUNC_WORDS and not re.search(r"[,;:.!?]\s*$", cur[i - 1]["text"]):
                        sc -= float(os.environ.get("RG_FUNC", "0"))   # (off: the team does end lines on "the")
                    return sc
                j = max(ok, key=split_score)
                close(cur[:j])
                cur = cur[j:]
    close(cur)
    return out


SPLIT_LATIN_W = 0.70        # an English / Malay screen line is at most 70 % of the screen wide
SPLIT_HAN_MAX = 10          # a Chinese screen line has at most 10 characters
SPLIT_TH_MAX = 20           # a Thai row longer than this (letters, not counting vowel / tone marks) is cut at
SPLIT_TH_MIN = 6            # a space of its own, each part at least this long (Studio, Dec 2026)


_jieba = None


def mark_word_starts(W):
    """Chinese words of a row (jieba): w["_wb"] = True on a word that starts a Chinese word, False inside
    one. False when jieba is not there."""
    global _jieba
    try:
        if _jieba is None:
            import logging
            import jieba
            jieba.setLogLevel(logging.WARNING)
            _jieba = jieba
    except Exception:
        _jieba = False
    if not _jieba:
        return False
    chars, owner = [], []
    for k, w in enumerate(W):
        for c in w["text"]:
            if not c.isspace():
                chars.append(c)
                owner.append(k)
    text = "".join(chars)
    try:                                                # 繁體 judged as 简体 (jieba's words are 简体)
        from opencc import OpenCC
        s_ = OpenCC("t2s").convert(text)
        text = s_ if len(s_) == len(text) else text
    except Exception:
        pass
    starts, o = set(), 0
    for tok in _jieba.cut(text, HMM=False):
        starts.add(o)
        o += len(tok)
    first = {}
    for pos, k in enumerate(owner):
        first.setdefault(k, pos)
    for k, w in enumerate(W):
        w["_wb"] = first.get(k, 0) in starts
    return True


def _th_len(ws):
    """Letters of a Thai / mixed row, vowel and tone marks above / below not counted."""
    return sum(1 for w in ws for c in w["text"] if c.isalnum() and not is_mark(c) and
               not ("\u0e31" <= c <= "\u0e3a" or "\u0e47" <= c <= "\u0e4e"))


def thai_space_cut(ws):
    """A Thai row over SPLIT_TH_MAX letters cut at its space nearest the middle (both parts at least
    SPLIT_TH_MIN letters), again while a part is still too long."""
    n = _th_len(ws)
    if n <= SPLIT_TH_MAX:
        return [ws]
    best = None
    for i in range(1, len(ws)):
        if not (ws[i - 1]["text"][-1:].isspace() or ws[i]["text"][:1].isspace()):
            continue
        a_, b_ = _th_len(ws[:i]), _th_len(ws[i:])
        if a_ < SPLIT_TH_MIN or b_ < SPLIT_TH_MIN:
            continue
        if best is None or abs(a_ - b_) < best[0]:
            best = (abs(a_ - b_), i)
    if best is None:
        return [ws]
    i = best[1]
    return thai_space_cut(ws[:i]) + thai_space_cut(ws[i:])


def split_rows(rows):
    """The team's rules for screen lines, applied to whatever lyrics were given (the lines are kept, only
    split where they break a rule):
    - a word with a capital letter in the middle of a line starts a new line ("HI my name is Lee / How old
      are you"), except I / I'm, ALL-CAPS words and names
    - English / Malay: a line at most 70 % of the screen wide (Calibri, size 100, as in the .kas)
    - Chinese: at most 10 characters a line
    A line that is too long is cut into as few, as even parts as possible, at a comma or pause if there is one."""
    import math
    try:
        from fontTools.ttLib import TTFont
        cal = handbook_font("latin")
        meas = Measure(TTFont(str(cal), fontNumber=0, lazy=True)) if cal else None
    except Exception:
        meas = None
    fs = round(100 / meas.em) if meas else 0
    max_px = SPLIT_LATIN_W * 1920

    def width(ws):
        t = "".join(w["text"] for w in ws).strip()
        return meas.width(t, fs) if meas else len(t) * 45.0     # (about 45 px a letter in Calibri 100)

    def n_han(ws):
        return sum(1 for w in ws for c in w["text"] if HAN_RE.match(c))

    all_w = re.findall(r"[A-Za-z][A-Za-z'’]*", " ".join(r["text"] for r in rows))
    lower_seen = {x.lower() for x in all_w if x[0].islower()}
    try:
        common = known_words()
    except Exception:
        common = {}
    try:
        names = name_words()
    except Exception:
        names = {}
    i_form = re.compile(r"I(['’](m|ll|ve|d|ma))?$")

    def first_word(t):
        m_ = re.match(r"\s*[\"'“‘(]*([A-Za-z][A-Za-z'’]*)", t)
        return m_.group(1) if m_ else ""

    def cap_break(prev, w, nxt=None):
        word = first_word(w["text"])
        if not word or not word[0].isupper() or i_form.match(word) or (len(word) > 1 and word.isupper()):
            return False
        nw = first_word(nxt["text"]) if nxt else ""
        if nw and nw[0].isupper() and not i_form.match(nw) and not nw.isupper() and \
                (names.get(nw.lower(), (0, 0))[0] > names.get(nw.lower(), (0, 0))[1] or nw.lower() not in lower_seen):
            return False                                   # a two-word name: Hong Kong, New York
        if prev["text"] and not prev["text"][-1].isspace() and not w["text"][:1].isspace() \
                and not re.search(r"[\s,.!?;:]$", prev["text"]):
            return False                                   # inside one written word
        pw = re.findall(r"[A-Za-z][A-Za-z'’]*", prev["text"])
        if pw and pw[-1][0].isupper() and not i_form.match(pw[-1]) and not pw[-1].isupper():
            return False                                   # Hong Kong, Monster High
        lw = word.lower()
        cap_n, low_n = names.get(lw, (0, 0))
        if cap_n + low_n >= 2:
            return not (cap_n > low_n)                     # God, Tuhan: a name; How, My, Hey: a new line
        if lw not in lower_seen and common.get(lw, 0) < 30:
            return False                                   # an unknown name (Arabella)
        return True

    strict = [False]

    def can_cut(ws, i):
        a_, b_ = ws[i - 1]["text"], ws[i]["text"]
        if HAN_RE.search(a_[-1:] or "") or HAN_RE.search(b_[:1] or ""):
            # Chinese: between two words (jieba), never inside one (回过 / 头, 早已 / 经, 所 / 有美梦)
            return not strict[0] or ws[i].get("_wb", True) or at_space(ws, i)
        return bool(a_ and (a_[-1].isspace() or b_[:1].isspace() or re.search(r"[,.!?;:，。！？、]$", a_)))

    def at_space(ws, i):
        return ws[i - 1]["text"][-1:].isspace() or ws[i]["text"][:1].isspace()

    def cut_even(ws, too_long, k, spaces_only=False):
        """k parts, as even as possible, each fitting; the cut moved to a comma / pause nearby."""
        n = len(ws)
        best = None

        def size(seg):
            return n_han(seg) if han else width(seg)
        total = size(ws)
        import itertools
        cands = [i for i in range(1, n) if can_cut(ws, i) and (not spaces_only or at_space(ws, i))]
        if len(cands) > 18:                                # (long line: only cuts near the even points)
            tgt = [total * j / k for j in range(1, k)]
            acc, pos = 0.0, []
            for i in range(1, n):
                acc = size(ws[:i])
                pos.append((i, acc))
            near = set()
            for t_ in tgt:
                for i, s_ in sorted(pos, key=lambda p: abs(p[1] - t_))[:6]:
                    if can_cut(ws, i):
                        near.add(i)
            cands = sorted(near)
        for cuts in itertools.combinations(cands, k - 1):
            b = [0, *cuts, n]
            segs = [ws[b[j]:b[j + 1]] for j in range(k)]
            if any(too_long(s) for s in segs):
                continue
            sizes = [size(s) for s in segs]
            cost = max(sizes) - min(sizes)
            for c in cuts:
                gap = ws[c]["start"] - ws[c - 1]["end"]
                # a space the lyrics have inside a Chinese row is where the phrase ends: cut there first
                # (丁当 - 很爱过 "没有地久没有天长 没有最美的花" was cut 天 / 长; "每当想起你的时 / 候")
                sp_ = han and (ws[c - 1]["text"][-1:].isspace() or ws[c]["text"][:1].isspace())
                cost -= (total / k) * (0.15 * min(gap, 1.0) +
                                       (0.25 if re.search(r"[,.!?;:，。！？、]\s*$", ws[c - 1]["text"]) else 0) +
                                       (0.6 if sp_ else 0) -
                                       # a line never starts with 的 / 了 / 着 ... (谢谢你守护我 / 的每一分)
                                       (0.5 if han and ws[c]["text"].strip()[:1] in "的了着著吗呢吧啊呀么" else 0))
            if best is None or cost < best[0]:
                best = (cost, segs)
        return best[1] if best else None

    out = []
    for r in rows:
        W = [dict(w) for w in r["words"]]
        if not W:
            out.append(r)
            continue
        han = n_han(W) > 0 and not KANA_RE.search(r["text"])
        strict[0] = han and n_han(W) > SPLIT_HAN_MAX and mark_word_starts(W)
        latin = not han and bool(re.search(r"[A-Za-z]", r["text"])) and not HANGUL_RE.search(r["text"]) \
            and not THAI_RE.search(r["text"]) and not KANA_RE.search(r["text"])
        pieces, cur = [], [W[0]]
        for j, w in enumerate(W[1:], 1):
            if latin and cap_break(cur[-1], w, W[j + 1] if j + 1 < len(W) else None):
                pieces.append(cur)
                cur = []
            cur.append(w)
        pieces.append(cur)
        if han:
            too_long = lambda s: n_han(s) > SPLIT_HAN_MAX
            parts_of = lambda s: math.ceil(n_han(s) / SPLIT_HAN_MAX)
        elif latin:
            too_long = lambda s: width(s) > max_px and len(s) > 1
            parts_of = lambda s: math.ceil(width(s) / max_px)
        else:
            too_long, parts_of = (lambda s: False), (lambda s: 1)
        segs = []
        if THAI_RE.search(r["text"]) and not han:
            # Thai: a long row moves the part after a space to the next line (only at the row's own spaces)
            pieces = [x for pc in pieces for x in thai_space_cut(pc)]
        for pc in pieces:
            if too_long(pc):
                k = max(2, parts_of(pc))
                got = None
                while got is None and k <= len(pc):
                    got = cut_even(pc, too_long, k)
                    k += 1
                if got is None and strict[0]:                  # no way between words: anywhere, as before
                    strict[0], k = False, max(2, parts_of(pc))
                    while got is None and k <= len(pc):
                        got = cut_even(pc, too_long, k)
                        k += 1
                # Chinese cut inside a phrase while one more line would cut only at the row's spaces: that
                # ("多少天 多少夜 / 爱一个人很难 / 爱自己更难", not "... 爱一个 / 人很难 ...")
                if han and got and len(got) > 1:
                    b_ = [0]
                    for g_ in got[:-1]:
                        b_.append(b_[-1] + len(g_))
                    if not all(at_space(pc, i) for i in b_[1:]):
                        alt = cut_even(pc, too_long, len(got), spaces_only=True) or \
                            cut_even(pc, too_long, len(got) + 1, spaces_only=True)
                        got = alt or got
                segs += got or [pc]
            else:
                segs.append(pc)
        if len(segs) == 1:
            out.append(r)
            continue
        for seg in segs:
            seg = [{k_: v_ for k_, v_ in w.items() if k_ != "_wb"} for w in seg]
            seg[0]["text"] = seg[0]["text"].lstrip()
            seg[-1]["text"] = seg[-1]["text"].rstrip()
            out.append(dict(r, text="".join(w["text"] for w in seg).strip(), words=seg))
    return out


# ---------------------------------------------------------------- fonts & ASS
def handbook_font(group):
    """The handbook's lyric font file on this PC: Calibri (Latin) or 方正粗圆 (Chinese etc.), or None."""
    if group == "latin":
        for p in (Path("C:/Windows/Fonts/calibri.ttf"), Path("/Library/Fonts/Calibri.ttf")):
            if p.exists():
                return p
        return None
    if group in ("asian_trad", "asian_ja"):
        # 粤语 / 闽南语 / 日语: a Traditional (繁体) font — 方正细圆繁体, else Microsoft JhengHei
        p = trad_font()[1]
        if p:
            return p
    found = {}
    try:
        import winreg
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                key = winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts")
            except OSError:
                continue
            i = 0
            while True:
                try:
                    name, val, _ = winreg.EnumValue(key, i)
                except OSError:
                    break
                i += 1
                p = Path(val) if Path(val).is_absolute() else Path("C:/Windows/Fonts") / val
                if not p.exists():
                    continue
                # the team's files use 方正细圆简体 (FZXiYuan); 方正粗圆 (handbook) if that is all there is
                if "XiYuan" in name or "细圆" in name:
                    found.setdefault("xi", p)
                elif "CuYuan" in name or "粗圆" in name:
                    found.setdefault("cu", p)
    except ImportError:
        pass
    return found.get("xi") or found.get("cu")


SCRIPT_FONTS = [  # Windows fonts that have the letters 方正细圆 lacks, first = preferred
    # Korean: 方正细圆 has no Hangul, so SAYATOO draws it with Windows' thin Malgun Gothic (TXT - DREAMER video)
    "C:/Windows/Fonts/malgun.ttf", "C:/Windows/Fonts/malgunbd.ttf",
    "C:/Windows/Fonts/LeelaUIb.ttf", "C:/Windows/Fonts/LeelawUI.ttf",        # Thai
    "C:/Windows/Fonts/tahomabd.ttf",
    "C:/Windows/Fonts/NirmalaB.ttf", "C:/Windows/Fonts/Nirmala.ttf", "C:/Windows/Fonts/Nirmala.ttc",  # Tamil
    "C:/Windows/Fonts/YuGothB.ttc", "C:/Windows/Fonts/msgothic.ttc",         # Japanese
]


def lyric_font(group, text):
    """The handbook font, unless it is missing letters this song needs (方正粗圆 has no Korean, Thai or
    Tamil): then a Windows font that has them. Measuring and drawing with the same font keeps the
    colour wipe and the pinyin / romaji exactly over the letters."""
    from fontTools.ttLib import TTFont
    if KANA_RE.search(text) and group != "asian_ja" and Path("C:/Windows/Fonts/msyh.ttc").exists():
        # (Japanese now has its own group with a Traditional font; this is only for kana in another group)
        return Path("C:/Windows/Fonts/msyh.ttc")
    need = {ord(c) for c in text if not c.isspace() and unicodedata.category(c)[0] in "LM"}

    def coverage(p):
        try:
            cm = TTFont(str(p), fontNumber=0, lazy=True).getBestCmap() or {}
            return sum(c in cm for c in need) / max(1, len(need))
        except Exception:
            return 0.0
    first = handbook_font(group)
    if not need or (first and coverage(first) >= 0.99):
        return first
    cands = [(coverage(p), -k, p) for k, p in enumerate([first, *map(Path, SCRIPT_FONTS)]) if p and Path(p).exists()]
    best = (max(cands)[0], max(cands)[2]) if cands else (0, first)      # ties: the earlier font in the list
    if best[1] != first:
        print(f"  (the handbook font lacks some letters of this song: using {Path(best[1]).stem} for the video)")
    return best[1]


def pick_font(work, prefer=None):
    from fontTools.ttLib import TTFont
    cands = [HERE / "fonts" / "NotoSansCJKsc-Black.otf",
             Path("/System/Library/Fonts/STHeiti Medium.ttc"),
             Path("/System/Library/Fonts/Hiragino Sans GB.ttc"),
             Path("C:/Windows/Fonts/msyhbd.ttc"), Path("C:/Windows/Fonts/msyh.ttc"), Path("C:/Windows/Fonts/simhei.ttf"),
             Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc")]
    if prefer:
        cands.insert(0, Path(prefer))
    extra = os.environ.get("KARAOKE_FONT")
    if extra:
        cands.insert(0, Path(extra))
    for p in cands:
        if p.exists():
            try:
                f = TTFont(str(p), fontNumber=0, lazy=True)
                fam = f["name"].getDebugName(1)
                fd = work / "fonts"
                fd.mkdir(exist_ok=True)
                dest = fd / (p.name if p.suffix else p.name + ".ttf")
                if not dest.exists():
                    shutil.copy(p, dest)
                return fam, f
            except Exception:
                continue
    sys.exit("✖ No suitable font found. Run setup.sh again.")


class Measure:
    def __init__(self, font):
        self.cmap = font.getBestCmap() or {}
        self.hmtx = font["hmtx"]
        self.upm = font["head"].unitsPerEm
        hh = font["hhea"]
        # libass treats the font size as the font's line height (Windows ascent+descent when the font
        # has them, like VSFilter), not the em size
        os2 = font["OS/2"] if "OS/2" in font else None
        if os2 is not None and (os2.usWinAscent + os2.usWinDescent) > 0:
            self.em = self.upm / (os2.usWinAscent + os2.usWinDescent)
            self.desc = os2.usWinDescent / (os2.usWinAscent + os2.usWinDescent)   # part of the line below the baseline
        else:
            self.em = self.upm / max(1, (hh.ascent - hh.descent)) if hh.ascent else 1.0
            self.desc = -hh.descent / max(1, hh.ascent - hh.descent) if hh.ascent else 0.22

    def adv(self, ch, fs):
        g = self.cmap.get(ord(ch))
        u = self.hmtx[g][0] if g and g in self.hmtx.metrics else self.upm * 0.6
        return u / self.upm * fs * self.em

    def width(self, text, fs):
        return sum(self.adv(ch, fs) for ch in text)


class MixMeasure:
    """Widths for a line drawn the way 卡拉字幕精灵 draws it: the main lyric font, but the characters in
    the .kas "specific" range (0-1023: all Latin letters) in the specific font (Arial), plus the .kas
    letter spacing (tracking). Same interface as Measure."""

    def __init__(self, main, spec=None, lo=0, hi=-1, track=0.0):
        self.main, self.spec, self.lo, self.hi, self.track = main, spec, lo, hi, track
        self.em, self.desc, self.upm = main.em, main.desc, main.upm

    def in_spec(self, ch):
        return self.spec is not None and self.lo <= ord(ch) <= self.hi

    def adv(self, ch, fs):
        if self.in_spec(ch):
            # the same em size in the other font: \fs there is em / that font's em
            base = self.spec.adv(ch, fs * self.main.em / self.spec.em)
        else:
            base = self.main.adv(ch, fs)
        return base + self.track

    def width(self, text, fs):
        return sum(self.adv(ch, fs) for ch in text)


def font_file(family, bold=False):
    """The Windows font file of a font family name as 卡拉字幕精灵 shows it ("Calibri", "方正细圆简体",
    "Arial"), the bold file when asked and there is one; None if not installed."""
    if not family:
        return None
    found = {}
    try:
        import winreg
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                key = winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts")
            except OSError:
                continue
            i = 0
            while True:
                try:
                    name, val, _ = winreg.EnumValue(key, i)
                except OSError:
                    break
                i += 1
                nm = re.sub(r"\s*\((TrueType|OpenType)\)\s*$", "", name, flags=re.I).strip().lower()
                p = Path(val) if Path(val).is_absolute() else Path("C:/Windows/Fonts") / val
                if p.exists():
                    for part in nm.split(" & "):
                        found.setdefault(part.strip(), p)
    except ImportError:
        return None
    f = family.strip().lower()
    if bold and (f + " bold") in found:
        return found[f + " bold"]
    return found.get(f) or found.get(f + " regular")


def kas_style(path):
    """The look a .kas asks for (what 卡拉字幕精灵 shows): font, bold, size, letter spacing, the font for the
    Latin range, the two rows' places (on a 1080-line screen), pinyin font and size."""
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8-sig")) if not isinstance(path, dict) else path
        st = d["lyrics"][0]["style"]
        sh = float((d.get("global") or {}).get("screen.height") or 1080) or 1080.0
        f = 1080.0 / sh
        ph = (st.get("phonetic") or [{}])[0]
        return {
            "family": st.get("font.family"), "bold": "bold" in str(st.get("font.style", "")).lower(),
            "size": float(st.get("font.size", 100)), "tracking": float(st.get("font.tracking", 0) or 0),
            "spec_family": st.get("font.specific.family"),
            "spec_lo": int(st.get("font.specific.unicode_range.lower", 0) or 0),
            "spec_hi": int(st.get("font.specific.unicode_range.upper", -1) if st.get("font.specific.family") else -1),
            "row1": (float(st.get("layout.row1.offset.x", 100)), float(st.get("layout.row1.offset.y", 840)) * f),
            "row2": (float(st.get("layout.row2.offset.x", -100)), float(st.get("layout.row2.offset.y", 970)) * f),
            "ph_family": ph.get("font.family") or "Arial", "ph_scale": float(ph.get("scale", 0.5) or 0.5),
        }
    except Exception:
        return None


def ts(t):
    cs = int(round(max(0.0, t) * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def ass_color(hexs):
    h = hexs.lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        sys.exit("✖ --color must look like #FFC247")
    return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def esc(s):
    return s.replace("\\", "＼").replace("{", "（").replace("}", "）")


BREAK = 8.0    # a pause longer than this (instrumental part) clears the screen
DOTS_PAUSE = 15.0   # countdown dots only before the first line and after a pause this long
DOTS_PHON_LIFT = 0.40  # with pinyin / romaji the dots go this much (x font size) higher: at 0.18 they touched the
#                         tone marks (王谦，陈华 - YOU ARE: the dots sat on "wàng"), Dec 2026
# seconds each word's wipe starts before its sound. 0.05 s came from one fixed .kas (DEAN LEWIS - HURTLESS); on all
# 35 team songs (5 per language, Dec 19 2026) every word still came 0.08 s late (median, first words and the rest
# alike, all languages but Cantonese), and 0.13 s put 92.2 % of lines within 0.3 s vs 91.4 % (0.09-0.15: 92.0-92.2,
# 0.20: 91.6). RACE_LEAD changes it.
TEAM_LEAD = float(os.environ.get("RACE_LEAD", "0.13"))


def line_voices(L, work, thr=None):
    """For a duet: does a man or a woman sing each line? Judged by how high the voice is: above thr Hz =
    female (the team's TIARA ANDINI & ARSY WIDIANTO: his lines 130-270 Hz, hers 260-470 Hz, so 285 Hz gets
    9 of 10 right), or, without thr, compared with the rest of the song (higher half = female)."""
    import wave
    import numpy as np
    vf = work / "vocals16k.wav"
    if not vf.exists() or len(L) < 4:
        return None
    with wave.open(str(vf)) as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
    n_, hop = 1024, 512
    lo_k, hi_k = int(sr / 900), int(sr / 70)

    def f0(seg):
        if len(seg) < n_:
            return None
        rms = np.sqrt(np.mean(seg ** 2)) + 1e-9
        out = []
        for k in range(0, len(seg) - n_, hop):
            fr = seg[k:k + n_] * np.hanning(n_)
            if np.sqrt(np.mean(fr ** 2)) < rms * 0.7:
                continue
            ac = np.fft.irfft(np.abs(np.fft.rfft(fr, 2 * n_)) ** 2)[:n_]
            ac /= ac[0] + 1e-9
            j = lo_k + int(np.argmax(ac[lo_k:hi_k]))
            if ac[j] > 0.5:
                out.append(sr / j)
        return float(np.median(out)) if len(out) >= 3 else None

    hz = [f0(x[int(l["start"] * sr):int(l["end"] * sr)]) for l in L]
    known = [h for h in hz if h]
    if len(known) < 4:
        return None
    mid = float(thr) if thr else float(np.median(known))
    return [None if h is None else ("female" if h > mid else "male") for h in hz]


DUET_LABELS = {   # the team's singer labels: Malay / Indonesian songs, Chinese songs, the rest
    "malay": {"male": "L :", "female": "P :", "both": "Bersama ："},
    "chinese": {"male": "男 ：", "female": "女 ：", "both": "合 ："},
    "other": {"male": "M :", "female": "F :", "both": "Both :"},
}


def duet_labels(name):
    lang = ([p.strip() for p in re.split(r"\s+[-–]\s+", name or "")] or [""])[-1].lower()
    if re.search(r"马来|印尼|malay|melayu|indonesia", lang):
        return DUET_LABELS["malay"]
    if re.search(r"华|中文|国语|粤|福建|闽南|客家|潮州|mandarin|chinese|cantonese|hokkien", lang):
        return DUET_LABELS["chinese"]
    return DUET_LABELS["other"]


def song_median_pitch(L, work):
    """The singing's typical pitch (Hz) over the whole song, or None."""
    import wave
    import numpy as np
    vf = work / "vocals16k.wav"
    if not vf.exists():
        return None
    with wave.open(str(vf)) as w:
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


def resolve_voice(a, L, work):
    """Who sings — the singers looked up (Wikidata): a man, a woman, or both = a duet; in a duet each line by
    how high it is sung. A singer not found: a guess from how high the song is sung (said in the report).
    Sets a.voice and, for a duet, each line's colour and the 男 / 女 label where the singer changes."""
    parts = [p.strip() for p in re.split(r"\s+[-–]\s+", a.name or "")]
    singers = a.artist or (parts[0] if len(parts) >= 3 else "")
    _t, feat = title_and_feat(a.title or (parts[1] if len(parts) >= 3 else ""))
    found = {}
    if os.environ.get("RACE_WEB", "1") == "1":
        for n in (singer_names(singers) + feat)[:5]:          # "HEAVEN BABY FT. ZAYN": ZAYN sings too
            g = singer_gender(n)
            if g:
                found[n] = g
    gs = set(found.values()) - {"group"}
    how = "looked up: " + ", ".join(f"{n} = {g}" for n, g in found.items()) if found else ""
    if "male" in gs and "female" in gs:
        voice = "duet"
    elif gs:
        voice = gs.pop()
    else:
        hz = None
        try:
            hz = song_median_pitch(L, work)
        except Exception:
            pass
        voice = "female" if (hz and hz > 300) else "male"
        how = f"singer not found online — guessed from the voice ({hz:.0f} Hz), please check" if hz else \
            "singer not found online — guessed, please check"
    a.voice = voice
    a.voice_how = how
    if voice == "duet":
        lv = None
        try:
            lv = line_voices(L, work, thr=float(os.environ.get("RACE_DUET_HZ", "285")))
        except Exception:
            lv = None
        labs = duet_labels(a.name)
        prev = None
        for i, l in enumerate(L):
            v = (lv[i] if lv else None) or prev or "male"
            l["voice"] = v
            l["color"] = "#{:02X}{:02X}{:02X}".format(*KAS_VOICE_RGB[v])
            if v != prev:                                  # label where the singer changes, as the team does
                l["label"] = labs.get(v, labs["both"])
            prev = v
    return voice


def screen_times(lines):
    """When each screen line appears and disappears (two lines take turns in their own slot).
    A sung line stays until the NEXT line reaches its second word, then the line after that takes its
    place at once: no empty slot between lines. Only a long instrumental part clears the screen."""
    n = len(lines)
    de = []
    for i, L in enumerate(lines):
        if i + 1 >= n:
            de.append(L["end"] + 1.0)
            continue
        nxt = lines[i + 1]
        if nxt["start"] - L["end"] > BREAK:
            de.append(L["end"] + 1.0)                      # instrumental break: clear after the line
            continue
        # the next line's 2nd sung unit: 2nd word in English / Malay, 2nd CHARACTER in Chinese / Japanese /
        # Korean (見え: え), the way SAYATOO swaps the lines
        units = [u for w in nxt["words"] for u in kas_units(w, nxt["start"])]
        t_sw = units[1][1] / 1000 if len(units) > 1 else nxt["words"][0]["end"]
        e = max(L["end"], t_sw)
        if i + 2 < n:
            e = min(e, max(L["end"], lines[i + 2]["start"] - 0.1))   # the line after must be in time
        de.append(e)
    def opens(i):                                          # first line after the song start / a long pause
        return i == 0 or lines[i]["start"] - lines[i - 1]["end"] >= DOTS_PAUSE

    starts = section_starts(lines)
    ds = []
    for i, L in enumerate(lines):
        s = L["start"]
        if starts[i]:
            # first line after the start / a pause: top-left, alone on a clear screen
            d = max(0.0, s - 5.0) if opens(i) else max(0.0, s - 2.5)
        elif starts[i - 1]:
            d = ds[i - 1]                                  # the 2nd line shows together with the 1st (as SAYATOO)
        else:
            d = de[i - 2] + 0.05                           # straight into the slot that just freed up
        ds.append(min(d, max(0.0, s - 0.05)))
    return ds, de


def section_starts(lines):
    """True for the first line of the song and the first line after a pause (the screen was cleared)."""
    return [i == 0 or lines[i]["start"] - lines[i - 1]["end"] > BREAK for i in range(len(lines))]


def line_slots(lines):
    """Which row each screen line goes in: 0 = top-left, 1 = bottom-right, taking turns — and after every
    pause the singing starts again top-left, as at the start of the song."""
    out, s = [], 1
    for st in section_starts(lines):
        s = 0 if st else 1 - s
        out.append(s)
    return out


def build_ass(lines, W, H, fam, meas, a):
    sung, white, dark = ass_color(a.color), "&H00FFFFFF", "&H00180808"
    fs = round(H * 0.068 * a.size)
    ol = max(2, round(fs * 0.12))
    mlr = round(W * 0.06)
    mv_low = round(H * (0.12 if a.position == "top" else 0.06))
    mv_high = mv_low + round(fs * 1.3)
    top = a.position == "top"
    stagger = a.layout == "stagger"
    # slot 0 = upper line, slot 1 = lower line
    if top:
        al0, al1 = (7, 9) if stagger else (8, 8)
        mv = (mv_low, mv_high)
    else:
        al0, al1 = (1, 3) if stagger else (2, 2)
        mv = (mv_high, mv_low)
    hb = getattr(a, "hb_group", None)
    if hb and stagger and not top:
        # CLD Knowledge Handbook 8.4, same as the .kas: size 100 on a 1920x1080 screen,
        # top line X100 / bottom line X-100 from the edges, line centres at the handbook Y values
        cfg = dict(KAS_STYLE[hb])
        ks_ = getattr(a, "kas_style", None)
        if ks_:
            # exactly what the .kas asks for (the team may change size / rows in the editor)
            cfg.update(size=ks_["size"], row1=ks_["row1"], row2=ks_["row2"])
        k = H / 1080
        # Measured against a 卡拉字幕精灵 screenshot: size 100 = 100 px em on a 1080-line screen,
        # the row Y value is where the letters stand (baseline), X is from the screen edge.
        em_px = cfg["size"] * k * a.size
        fs = round(em_px / meas.em)
        ol = max(1, round(2 * k))                          # unsung: thin black edge (.kas stroke 2)
        ol_sung = max(2, round(4 * k))                     # sung: white edge (.kas effect stroke 4)
        shad = max(1, round(3 * k))                        # .kas shadow: distance 4 at 45° = 3 px right, 3 px down
        mlr = round(abs(cfg["row1"][0]) * W / 1920)
        below = fs * meas.desc                             # line box reaches this far under the baseline
        mv = (round(H - cfg["row1"][1] * k - below), round(H - cfg["row2"][1] * k - below))
    else:
        hb = None
        shad = 0

    ks_b = getattr(a, "kas_style", None) or {}
    # .kas font.style Bold: the renderer cannot embolden a font without a bold file (方正细圆), so the
    # letters are thickened by a stroke in their own colour, with the usual edge around that
    bold_w = max(1, round(cfg["size"] * (H / 1080) / 45)) if (hb and ks_b.get("bold")) else 0
    lyr_bold = 0
    lyr_sp = round(getattr(meas, "track", 0.0), 2)        # .kas font.tracking (letter spacing)

    def style(name, align, size, marginv, prim=None, outl=None, width=None, shadow=0, font=None, lyric=False):
        back = "&H00000000" if shadow else "&H64000000"
        b_, sp_ = (lyr_bold, lyr_sp) if lyric else (0, 0)
        return (f"Style: {name},{font or fam},{size},{prim or sung},{white},{outl or dark},{back},{b_},0,0,0,100,100,"
                f"{sp_},0,1,{width or ol},{shadow},{align},{mlr},{mlr},{marginv},1")

    extra_styles = []
    if hb:
        # handbook look: unsung = white with a black edge; sung = singer colour with a WHITE edge.
        # Base layer draws the white line; the sung layer on top is revealed left to right.
        black = "&H00000000"
        pfs = max(8, round(fs * 0.5))                      # .kas phonetic scale 0.5
        # pinyin / romaji in Arial, as in the team's .kas ("phonetic" font) and finished videos
        pyfont = "Arial" if Path("C:/Windows/Fonts/arial.ttf").exists() else fam
        # pinyin / romaji in three layers, so a sung syllable looks like the sung lyrics (singer's colour with a
        # WHITE edge), not dark blue on black: Py = white with a black edge (unsung), PyEdge = the white edge
        # that appears as each syllable is sung (\ko), PyFill = the singer's colour sweeping in (\kf)
        clear = "&HFF000000"
        extra_styles = [style("Py", 2, pfs, 0, white, black, max(1, round(ol * 0.8)), shad, pyfont),
                        f"Style: PyEdge,{pyfont},{pfs},{clear},{clear},{white},{clear},0,0,0,0,100,100,0,0,1,"
                        f"{max(1, round(ol_sung * 0.6))},0,2,{mlr},{mlr},0,1",
                        f"Style: PyFill,{pyfont},{pfs},{sung},{clear},{clear},{clear},0,0,0,0,100,100,0,0,1,"
                        f"0,0,2,{mlr},{mlr},0,1",
                        style("Base0", al0, fs, mv[0], white, black, ol, shad, lyric=True),
                        style("Base1", al1, fs, mv[1], white, black, ol, shad, lyric=True),
                        style("Slot0", al0, fs, mv[0], sung, white, ol_sung, shad, lyric=True),
                        style("Slot1", al1, fs, mv[1], sung, white, ol_sung, shad, lyric=True)]

    out = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}",
           "WrapStyle: 2", "ScaledBorderAndShadow: yes", "YCbCr Matrix: TV.709", "",
           "[V4+ Styles]",
           "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
           "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
           "Alignment, MarginL, MarginR, MarginV, Encoding",
           *(extra_styles or [style("Slot0", al0, fs, mv[0]), style("Slot1", al1, fs, mv[1])]),
           style("Title", 5, round(H * 0.085), 0),
           # opening credit card: white, bold, thin black edge and a soft shadow
           f"Style: Card,Segoe UI,{round(H * 0.06)},&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,"
           f"100,100,0,0,1,2,2,5,0,0,0,1", "",
           "[Events]",
           "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]

    def fixed_pos(st, marginv=0):
        """Where a lyric row's text sits, from its style (alignment + margins) — or the event's own vertical
        margin (the countdown dots sit above the line that way) — for an explicit \\pos."""
        m_ = re.match(r"^(Base|Slot)([01])$", st)
        if not m_:
            return None
        k_ = int(m_.group(2))
        al_, mv_ = (al0, mv[0]) if k_ == 0 else (al1, mv[1])
        if marginv:
            mv_ = marginv
        x_ = mlr if al_ in (1, 4, 7) else (W - mlr if al_ in (3, 6, 9) else W / 2)
        y_ = H - mv_ if al_ in (1, 2, 3) else (mv_ if al_ in (7, 8, 9) else H / 2)
        return round(x_, 1), round(y_, 1)

    def ev(t0, t1, st, text, marginv=0, layer=0):
        # separate layers stop libass from nudging events out of each other's way; lyric rows also get a
        # fixed \pos: two lines of the same row that touch for a moment (SELESA 2:51.16 "matian menjaga…" began
        # 0.04 s before "Sedangkan ku yang" ended) made libass push the sung copy one row down for the whole line
        p_ = fixed_pos(st, marginv)
        if p_ and "\\pos(" not in text and "\\move(" not in text:
            text = "{\\pos(%s,%s)}" % p_ + text
        out.append(f"Dialogue: {layer},{ts(t0)},{ts(t1)},{st},,0,0,{marginv},,{text}")

    py_col = [""]                                          # the current line's own colour tag, if any
    spec_fam = getattr(a, "spec_fam", None)

    def fontize(t):
        """Latin letters in the .kas "specific" font (Arial), the rest in the lyric font — as 卡拉字幕精灵."""
        if not (hb and spec_fam and isinstance(meas, MixMeasure) and meas.spec is not None):
            return t
        fs_sp = round(fs * meas.main.em / meas.spec.em)
        res, cur = [], None
        for ch in t:
            sp_ = meas.in_spec(ch) if not ch.isspace() else cur
            if sp_ != cur:
                res.append(f"{{\\fn{spec_fam}\\fs{fs_sp}}}" if sp_ else f"{{\\fn{fam}\\fs{fs}}}")
                cur = sp_
            res.append(ch)
        return "".join(res)

    def py_ev(t0, t1, head, body, slot):
        """One pinyin / romaji item: head = position tags, body = karaoke-timed text ({\\k..}{\\kf..}text)."""
        plain = re.sub(r"\{\\k[fo]?\d+\}", "", body)
        ev(t0, t1, "Py", "{" + head + "}" + plain, 0, 8 + 3 * slot)
        ev(t0, t1, "PyEdge", "{" + head + "}" + re.sub(r"\\kf(\d+)", r"\\ko\1", body), 0, 9 + 3 * slot)
        ev(t0, t1, "PyFill", "{" + head + py_col[0] + "}" + body, 0, 10 + 3 * slot)

    n = len(lines)
    if hb and not getattr(a, "no_card", False):
        # the team's opening card, always the first 5 seconds (song, singer, composer, lyricist, subtitles).
        # If lyrics (or their countdown dots / romaji) are on screen during it, the card moves up above them.
        ds0, _de0 = screen_times(lines) if n else ([], [])
        max_bottom = None
        if n and min(ds0[:2]) < 5.0:
            kk = H / 1080
            row1_y = cfg["row1"][1] * kk
            tops = [row1_y - em_px * 0.8]                          # the top lyric line
            if getattr(a, "hb_phon", None):
                tops.append(row1_y - em_px * 0.86 - 4 * kk - em_px * 0.55)   # romaji above it
            tops.append(H - (mv[0] + fs * 1.15 + (fs * DOTS_PHON_LIFT if getattr(a, "hb_phon", None) else 0)) - em_px * 0.55)
            max_bottom = min(tops) - 18 * kk                       # countdown dots above that
        try:
            out.extend(credit_card(a, W, H, t1=5.0, max_bottom=max_bottom))
        except Exception as ex:
            print(f"  (opening card skipped: {ex})")
    # title card
    elif (a.title or a.artist) and n:
        end = min(5.5, lines[0]["start"] - 1.0)
        if end > 1.5:
            t = esc(a.title or "")
            if a.artist:
                t += ("\\N" if t else "") + f"{{\\fs{round(H * 0.045)}\\c{white}}}" + esc(a.artist)
            ev(0.2, end, "Title", "{\\fad(300,600)}" + t, 0, 3)

    ds_, de = screen_times(lines)
    slots = line_slots(lines)                              # top-left again after every pause
    maxw = W - 2 * mlr
    for i, L in enumerate(lines):
        s = L["start"]
        d = ds_[i]
        slot = slots[i]
        py_col[0] = (ass_color(L["color"]).replace("&H00", "\\1c&H", 1) + "&") if L.get("color") else ""
        st = f"Slot{slot}"
        lab = (L.get("label") or "") if hb else ""
        if lab and not lab.endswith(" "):
            lab += " "
        w = meas.width(lab + L["text"], fs) + 2 * ol
        pre = ""
        sc = 100
        if w > maxw:
            sc = int(100 * maxw / w)
            pre = f"{{\\fscx{sc}\\fscy{sc}}}"
        if hb:
            # fade in / out like SAYATOO (trans-in / trans-out 500 ms in the team's .kas)
            fd = max(0, min(500, int((de[i] - d) * 1000 / 4)))
            fad = f"\\fad({fd},{fd})"
            # white line underneath, then the coloured line on top, uncovered word by word
            # the singer's label ("女 ：") in front, already in the singer's colour (not part of the wipe)
            lab_w = meas.width(lab, fs) * sc / 100 if lab else 0.0
            text = esc(lab) + "".join(esc(wd["text"]) for wd in L["words"])
            if bold_w:
                ev(d, de[i], f"Base{slot}", "{" + fad + f"\\bord{ol + bold_w}" + "}" + pre + fontize(text), 0, slot)
                ev(d, de[i], f"Base{slot}", "{" + fad + f"\\bord{bold_w}\\3c&HFFFFFF&\\shad0" + "}" + pre + fontize(text),
                   0, 3)
            else:
                ev(d, de[i], f"Base{slot}", "{" + fad + "}" + pre + fontize(text), 0, slot)
            tw = sum(meas.width(wd["text"], fs) for wd in L["words"]) * sc / 100 + lab_w
            x0 = mlr if slot == 0 else W - mlr - tw
            pad = ol_sung + 2
            tags = [fad, f"\\clip({int(x0 - pad - 1)},0,{int(x0 + lab_w - (0 if lab else pad))},{H})"]
            x0 += lab_w                                    # the sung words (and pinyin) start after the label
            cx = x0
            for j, wd in enumerate(L["words"]):
                # syllable by syllable where the timing AI placed them (gem, bi, then a held "ra" gets the long
                # time), so the wipe is never behind the voice on a long note; else the whole word evenly
                pcs = syllable_pieces(wd) or [(wd["text"], wd["start"], wd["end"])]
                for q, (ptxt, ps, pe) in enumerate(pcs):
                    cx += meas.width(ptxt, fs) * sc / 100
                    xe = cx + (pad if j == len(L["words"]) - 1 and q == len(pcs) - 1 else 0)
                    t1 = max(0, int(round((ps - d) * 1000)))
                    t2 = max(t1 + 10, int(round((pe - d) * 1000)))
                    tags.append(f"\\t({t1},{t2},\\clip({int(x0 - lab_w - pad)},0,{int(round(xe))},{H}))")
            if L.get("color"):                     # this line's own singer colour (男 / 女 / 合 in the .kas)
                tags.insert(0, ass_color(L["color"]).replace("&H00", "\\1c&H", 1) + "&")
            if bold_w:
                fill_c = (ass_color(L["color"]) if L.get("color") else sung).replace("&H00", "&H", 1) + "&"
                ev(d, de[i], st, "{" + "".join(tags) + f"\\bord{ol_sung + bold_w}" + "}" + pre + fontize(text), 0, slot + 4)
                ev(d, de[i], st, "{" + "".join(tags) + f"\\bord{bold_w}\\3c{fill_c}\\shad0" + "}" + pre + fontize(text),
                   0, 6 + slot)
            else:
                ev(d, de[i], st, "{" + "".join(tags) + "}" + pre + fontize(text), 0, slot + 4)
            # pinyin / romaji above each character, the same readings as in the .kas (SAYATOO: half size)
            phon = getattr(a, "hb_phon", None)
            kas_ph = any("phon" in wd for wd in L["words"])         # pinyin / romaji written in the .kas
            if not phon and any(wd.get("phon") for wd in L["words"]):
                phon = "zh"
            if phon:
                chars, ctime = [], []
                for wd in L["words"]:
                    t_ = wd["text"]
                    n_ = max(1, len(t_.rstrip()))
                    for q, c in enumerate(t_):
                        chars.append(c)
                        ctime.append((wd["start"] + (wd["end"] - wd["start"]) * q / n_,
                                      wd["start"] + (wd["end"] - wd["start"]) * (q + 1) / n_))
                rds = phonetic_for_chars(chars, phon)
                if kas_ph:
                    # the team's own pinyin / romaji from the .kas wins over the automatic one (a Hokkien
                    # phrase in a Mandarin song: 送给你 = "long ho li", not "sòng gěi nǐ"); none in the .kas = none
                    k_ = 0
                    for wd in L["words"]:
                        n_c = len(wd["text"])
                        idx = [k_ + q for q, ch in enumerate(wd["text"]) if not ch.isspace()]
                        k_ += n_c
                        if "phon" not in wd or not idx:
                            continue
                        ph = (wd["phon"] or "").strip()
                        for q in idx:
                            rds[q] = None
                        if not ph:
                            continue
                        parts = ph.split()
                        if len(parts) == len(idx) and len(idx) > 1:
                            for q, pt in zip(idx, parts):
                                rds[q] = pt
                        else:
                            rds[idx[0]] = ph
                            for q in idx[1:]:
                                rds[q] = ""
                row = cfg["row1"] if slot == 0 else cfg["row2"]
                f_ = sc / 100
                kh = H / 1080                             # (not `k`: the countdown dots below reuse that name)
                py_y = row[1] * kh - em_px * f_ * 0.86 - 4 * kh
                x = x0
                if phon == "ko":
                    # Korean: one romanization per word, syllables apart, centred over the word ("mi ro",
                    # "sok eul", "geol eo"), coloured syllable by syllable — as in the TXT - DREAMER video
                    q = 0
                    while q < len(chars):
                        cw = meas.adv(chars[q], fs) * f_
                        if not rds[q]:
                            x += cw
                            q += 1
                            continue
                        r_ = q
                        while r_ < len(chars) and rds[r_]:
                            r_ += 1
                        ww = sum(meas.adv(c, fs) * f_ for c in chars[q:r_])
                        txt_ = " ".join(rds[q:r_])
                        pw = meas.width(txt_, pfs) * f_
                        sq = f"\\fscx{max(60.0, ww * 1.02 / pw * 100) * f_:.0f}\\fscy{100 * f_:.0f}" if pw > ww * 1.02 \
                            else (f"\\fscx{100 * f_:.0f}\\fscy{100 * f_:.0f}" if f_ < 1 else "")
                        body = f"{{\\k{max(0, round((ctime[q][0] - d) * 100))}}}"
                        for j in range(q, r_):
                            body += f"{{\\kf{max(1, round((ctime[j][1] - ctime[j][0]) * 100))}}}" \
                                    + ("" if j == q else " ") + esc(rds[j])
                        py_ev(d, de[i], f"\\an2\\pos({x + ww / 2:.0f},{py_y:.0f}){sq}{fad}", body, slot)
                        x += ww
                        q = r_
                    chars = []                            # done
                elif phon in ("th", "ta"):
                    # Thai: one romanization per syllable, centred over the whole syllable (its vowels and
                    # tone marks are separate letters) — ying wan way laa paan bpai, as in GAWIN - GONE AWAY.
                    # Tamil: the same, one romanization per word (its vowel signs are separate letters too)
                    q, items = 0, []
                    pm = meas
                    try:                                  # the readings are drawn in Arial: measure them in Arial
                        from fontTools.ttLib import TTFont
                        if Path("C:/Windows/Fonts/arial.ttf").exists():
                            pm = Measure(TTFont("C:/Windows/Fonts/arial.ttf", lazy=True))
                    except Exception:
                        pm = meas
                    while q < len(chars):
                        if not rds[q]:
                            x += meas.adv(chars[q], fs) * f_
                            q += 1
                            continue
                        r_ = q + 1
                        while r_ < len(chars) and rds[r_] == "":
                            r_ += 1
                        ww = sum(meas.adv(c, fs) * f_ for c in chars[q:r_])
                        pw = pm.width(rds[q], pfs) * f_
                        scx = max(80.0, ww * 1.05 / pw * 100) if pw > ww * 1.05 else 100.0
                        k1 = max(0, round((ctime[q][0] - d) * 100))
                        k2 = max(1, round((ctime[r_ - 1][1] - ctime[q][0]) * 100))
                        items.append([x + ww / 2, pw * scx / 100, scx, k1, k2, rds[q]])
                        x += ww
                        q = r_
                    # keep the readings apart: a long one pushes the next ones right (never on top of
                    # each other: "yang mee", not "yangmee"); then pull the line back if it runs past the end
                    gap_ = 0.25 * pfs * f_
                    right = -1e9
                    for it in items:
                        it[0] = max(it[0], right + gap_ + it[1] / 2)
                        right = it[0] + it[1] / 2
                    if items and right > x + 0.15 * em_px * f_:
                        over = right - (x + 0.15 * em_px * f_)
                        for it in reversed(items):
                            it[0] -= over
                    for cx, aw, scx, k1, k2, rd in items:
                        sq = f"\\fscx{scx * f_:.0f}\\fscy{100 * f_:.0f}" if (scx < 100 or f_ < 1) else ""
                        py_ev(d, de[i], f"\\an2\\pos({cx:.0f},{py_y:.0f}){sq}{fad}",
                              f"{{\\k{k1}}}{{\\kf{k2}}}{esc(rd)}", slot)
                    chars = []
                for c, rd, (c0, c1) in zip(chars, rds, ctime):
                    cw = meas.adv(c, fs) * f_
                    if rd:
                        pw = meas.width(rd, pfs) * f_
                        sq = f"\\fscx{max(55.0, cw * 0.96 / pw * 100) * f_:.0f}\\fscy{100 * f_:.0f}" if pw > cw * 0.96 \
                            else (f"\\fscx{100 * f_:.0f}\\fscy{100 * f_:.0f}" if f_ < 1 else "")
                        k1 = max(0, round((c0 - d) * 100))
                        k2 = max(1, round((c1 - c0) * 100))
                        py_ev(d, de[i], f"\\an2\\pos({x + cw / 2:.0f},{py_y:.0f}){sq}{fad}",
                              f"{{\\k{k1}}}{{\\kf{k2}}}{esc(rd)}", slot)
                    x += cw
        else:
            parts = [pre]
            cur = int(round(d * 100))
            for wd in L["words"]:
                ws, we = int(round(wd["start"] * 100)), int(round(wd["end"] * 100))
                if ws > cur:
                    parts.append(f"{{\\k{ws - cur}}}")
                    cur = ws
                dur = max(1, we - cur)
                parts.append(f"{{\\kf{dur}}}{esc(wd['text'])}")
                cur += dur
            ev(d, de[i], st, "".join(parts), 0, slot)
        # countdown dots before a line that follows a long gap
        # countdown dots: before the first line, and after a pause of at least 15 s; coloured for whoever
        # sings that line (male blue / female red; in a duet each line is judged by its voice)
        gap = s if i == 0 else s - lines[i - 1]["end"]
        if (i == 0 and gap > 3) or gap >= DOTS_PAUSE:
            dm = mv[slot] + round(fs * 1.15)
            if hb and getattr(a, "hb_phon", None):
                dm += round(fs * DOTS_PHON_LIFT)           # above the pinyin / romaji, clear of its tone marks
            who = (getattr(a, "line_voices", None) or [None] * n)[i] or \
                (a.voice if getattr(a, "voice", "male") in ("male", "female") else "female")
            r_, g_, b_ = KAS_VOICE_RGB[who]
            if L.get("color"):
                h_ = L["color"].lstrip("#")
                r_, g_, b_ = int(h_[0:2], 16), int(h_[2:4], 16), int(h_[4:6], 16)
            col = f"\\1c&H{b_:02X}{g_:02X}{r_:02X}&"
            # SAYATOO-style: 4 dots close together, one goes out every second (lit.number 4)
            dot_st = f"Base{slot}" if hb else st
            # (as in SAYATOO: 3 dots with 3-4 s to go, the last one goes out 1 s before the singing)
            for nd in (4, 3, 2, 1):
                t0, t1 = s - nd - 1, s - nd
                if t0 >= 0.2:
                    ev(t0, t1, dot_st, f"{{\\fs{round(fs * 0.55)}{col}\\fsp3}}" + "●" * nd, dm, 2)
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- render
HAN_CHAR = re.compile(rf"[{HAN}]")


def line_pinyin(text):
    """Pinyin (tone marks) for every Han character in a line, using the whole line as context."""
    from pypinyin import pinyin, Style
    hans = [c for c in text if HAN_CHAR.match(c)]
    if not hans:
        return []
    return [p[0] for p in pinyin("".join(hans), style=Style.TONE, errors="ignore")]


def build_ass_pinyin(lines, W, H, fam, meas, a):
    """Same karaoke look, with Hanyu Pinyin above each Chinese character (wipes with it)."""
    sung, white, dark = ass_color(a.color), "&H00FFFFFF", "&H00180808"
    fs = round(H * 0.068 * a.size)
    pfs = round(fs * 0.38)
    ol, pol = max(2, round(fs * 0.12)), max(2, round(pfs * 0.16))
    mlr = round(W * 0.06)
    gap = round(fs * 1.95)
    if a.position == "top":
        first = round(H * 0.08) + round(pfs * 1.4) + fs
        ybase = [first, first + gap]
    else:
        low = H - round(H * 0.06)
        ybase = [low - gap, low]
    out = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}",
           "WrapStyle: 2", "ScaledBorderAndShadow: yes", "YCbCr Matrix: TV.709", "",
           "[V4+ Styles]",
           "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
           "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
           "Alignment, MarginL, MarginR, MarginV, Encoding",
           f"Style: Lyr,{fam},{fs},{sung},{white},{dark},&H64000000,0,0,0,0,100,100,0,0,1,{ol},0,1,0,0,0,1",
           f"Style: Py,{fam},{pfs},{sung},{white},{dark},&H64000000,0,0,0,0,100,100,0,0,1,{pol},0,2,0,0,0,1",
           f"Style: Title,{fam},{round(H * 0.085)},{sung},{white},{dark},&H64000000,0,0,0,0,100,100,0,0,1,"
           f"{ol},0,5,0,0,0,1", "",
           "[Events]",
           "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]

    def ev(t0, t1, st, text, layer=0):
        out.append(f"Dialogue: {layer},{ts(t0)},{ts(t1)},{st},,0,0,0,,{text}")

    n = len(lines)
    if (a.title or a.artist) and n:
        end = min(5.5, lines[0]["start"] - 1.0)
        if end > 1.5:
            t = esc(a.title or "")
            if a.artist:
                t += ("\\N" if t else "") + f"{{\\fs{round(H * 0.045)}\\c{white}}}" + esc(a.artist)
            ev(0.2, end, "Title", "{\\fad(300,600)}" + t, 6)
    ds_, de = screen_times(lines)
    for i, L in enumerate(lines):
        s = L["start"]
        d = ds_[i]
        slot = line_slots(lines)[i]
        y = ybase[slot]
        words = [dict(w) for w in L["words"]]
        words[0]["text"] = words[0]["text"].lstrip()
        words[-1]["text"] = words[-1]["text"].rstrip()
        text = "".join(w["text"] for w in words)
        width = meas.width(text, fs) + 2 * ol
        sc = min(1.0, (W - 2 * mlr) / width)
        if a.layout == "center":
            x0 = (W - width * sc) / 2
        else:
            x0 = mlr if slot == 0 else W - mlr - width * sc
        x0 += ol * sc
        scl = f"\\fscx{sc * 100:.0f}\\fscy{sc * 100:.0f}" if sc < 1 else ""
        parts = [f"{{\\an1\\pos({x0:.0f},{y}){scl}}}"]
        cur = round(d * 100)
        for w in words:
            ws_, we_ = round(w["start"] * 100), round(w["end"] * 100)
            if ws_ > cur:
                parts.append(f"{{\\k{ws_ - cur}}}")
                cur = ws_
            du = max(1, we_ - cur)
            parts.append(f"{{\\kf{du}}}{esc(w['text'])}")
            cur += du
        ev(d, de[i], "Lyr", "".join(parts), slot)
        # pinyin syllables centred over their characters
        pys = iter(line_pinyin(text))
        x = x0
        psc = f"\\fscx{max(70, sc * 100):.0f}\\fscy{max(70, sc * 100):.0f}" if sc < 1 else ""
        py_y = y - fs * 0.88 * sc
        for w in words:
            k1 = max(0, round((w["start"] - d) * 100))
            k2 = max(1, round((w["end"] - w["start"]) * 100))
            for c in w["text"]:
                cw = meas.adv(c, fs) * sc
                if HAN_CHAR.match(c):
                    py = next(pys, "")
                    if py:
                        # squeeze long syllables (e.g. "zhuàng") so neighbours never touch
                        base_sc = max(0.7, sc)
                        pw = meas.width(py, pfs) * base_sc
                        tag = psc
                        if pw > cw * 0.94:
                            fx = max(55.0, (cw * 0.94) / pw * 100) * base_sc
                            tag = f"\\fscx{fx:.0f}\\fscy{base_sc * 100:.0f}"
                        ev(d, de[i], "Py", f"{{\\an2\\pos({x + cw / 2:.0f},{py_y:.0f}){tag}}}"
                                           f"{{\\k{k1}}}{{\\kf{k2}}}{esc(py)}", 2 + slot)
                x += cw
        gp = s if i == 0 else s - lines[i - 1]["end"]
        if gp > 4:
            for k in (3, 2, 1):
                if s - k >= 0.2:
                    ev(s - k, s - k + 1, "Lyr", f"{{\\an1\\pos({x0:.0f},{y - fs * 1.3:.0f})"
                                                f"\\fs{round(fs * 0.45)}}}" + "● " * k, 4)
    return "\n".join(out) + "\n"


MAKERS = {"1": "Xiao Qing", "2": "Xiao Jin", "3": "Xiao Tian"}
CARD_FONTS = {  # family, file — Latin in a heavy rounded sans, Chinese / Japanese / Korean in their bold fonts
    "latin": ("Segoe UI", "C:/Windows/Fonts/segoeuib.ttf"),
    "cjk": ("Microsoft YaHei", "C:/Windows/Fonts/msyhbd.ttc"),
    "ko": ("Malgun Gothic", "C:/Windows/Fonts/malgunbd.ttf"),
}
_CARD_MEAS = {}


def card_measure(kind):
    if kind not in _CARD_MEAS:
        from fontTools.ttLib import TTFont
        try:
            _CARD_MEAS[kind] = Measure(TTFont(CARD_FONTS[kind][1], fontNumber=0, lazy=True))
        except Exception:
            _CARD_MEAS[kind] = None
    return _CARD_MEAS[kind]


def card_runs(text, em_px):
    """ASS text with the right font for each script run, and its width in pixels."""
    out, width, cur_kind, buf = [], 0.0, None, ""

    def kind_of(ch):
        if HANGUL_RE.match(ch):
            return "ko"
        if ord(ch) > 0x2E7F:
            return "cjk"
        return "latin"

    def flush():
        nonlocal width
        if not buf:
            return
        m = card_measure(cur_kind) or card_measure("latin")
        fs = round(em_px / m.em) if m else round(em_px)
        out.append(f"{{\\fn{CARD_FONTS[cur_kind][0]}\\fs{fs}}}" + esc(buf))
        width += m.width(buf, fs) if m else len(buf) * em_px * 0.55

    for ch in text:
        k = kind_of(ch) if not ch.isspace() else (cur_kind or "latin")
        if k != cur_kind:
            flush()
            cur_kind, buf = k, ""
        buf += ch
    flush()
    return "".join(out), width


def card_labels(lang):
    """Opening-card labels in the song's language: Chinese songs get Chinese, Malay / Indonesian songs
    Malay, everything else English. Returns ([singer, composer, lyricist, subtitles], separator)."""
    l = (lang or "").lower()
    if re.search(r"华|中文|国语|粤|福建|闽南|客家|潮州|mandarin|chinese|cantonese|hokkien", l):
        return ["歌星", "作曲", "作词", "字幕制作"], "："
    if re.search(r"马来|印尼|malay|melayu|indonesia", l):
        return ["Penyanyi", "Komposer", "Lirik", "Pembuatan Lirik"], " : "
    return ["Singer", "Composer", "Lyricist", "Subtitle Maker"], " : "


def card_date():
    """The month on the opening card's 字幕制作 line: MMYY of today (1226 = Dec 2026)."""
    import datetime
    return datetime.date.today().strftime("%m%y")


def credit_card(a, W, H, t1=5.0, max_bottom=None):
    """The opening card of every team video (first 5 s): song name in the middle at the top, then
    Singer / Composer / Lyricist / Subtitling : CLD_<maker>_<MMYY>, as in the BoA 步福 (HOHABA) sample."""
    import datetime
    k = H / 1080
    parts = [p.strip() for p in re.split(r"\s+[-–]\s+", a.name or "")]
    singer = a.artist or (parts[0] if len(parts) >= 3 else "")
    song = a.title or (parts[1] if len(parts) >= 3 else (a.name or ""))
    song = re.sub(r"\s*[（(](PINYIN|拼音)[)）]", "", song, flags=re.I).strip().upper()   # song name in capitals
    maker = MAKERS.get(str(getattr(a, "maker", "") or ""), getattr(a, "maker", "") or "")
    labels, sep = card_labels(getattr(a, "card_lang", "") or (parts[-1] if len(parts) >= 3 else ""))
    rows = [(labels[0], singer), (labels[1], getattr(a, "composer", "") or ""),
            (labels[2], getattr(a, "lyricist", "") or "")]
    if maker:
        rows.append((labels[3], f"CLD_{maker}_{card_date()}"))
    rows = [(lab, val.strip()) for lab, val in rows if val and val.strip()]
    ev = []
    fade = "\\fad(300,500)"
    look = f"\\bord{max(1, round(3.2 * k))}\\shad{max(1, round(3 * k))}\\4a&H50&\\blur0.6"
    items = []                                             # (alignment, x, y, text)
    if song:
        txt, _ = card_runs(song, 96 * k)                  # sample: title 675 px wide for 步福 (HOHABA)
        items.append((5, W / 2, 266 * k, txt))
    x0, y0_ = 302 * k, 459 * k                             # sample: left 302 px, lines 93 px apart
    maxw = W - x0 - 110 * k

    def layout(rows_, sc):
        em_, step__ = 61 * k * sc, 93 * k * sc             # sample: "Composer : … Jung Woo Kim、" ends at x 1640
        out_, y_ = [], y0_
        for lab, val in rows_:
            words = re.split(r"(?<=[、,，/&])\s*|\s+(?=\S)", f"{lab}{sep}{val}")
            line, lines_ = "", []
            for wd in words:
                cand = (line + ("" if line.endswith(("、", "，")) or not line else " ") + wd) if line else wd
                if line and card_runs(cand, em_)[1] > maxw:
                    lines_.append(line)
                    line = wd
                else:
                    line = cand
            lines_.append(line)
            for ln in lines_:
                out_.append((4, x0, y_, card_runs(ln, em_)[0]))
                y_ += step__
        return out_, y_ - step__ + em_ * 0.6, em_

    # the whole card always on screen, Subtitle Maker included (ENHYPEN - I WANT YOU: 11 songwriters each
    # for composer and lyricist pushed it off the bottom): smaller letters first, then long name lists
    # shortened to their first names
    floor_ = H - 30 * k
    lay, bottom_, em = layout(rows, 1.0)
    for sc in (0.9, 0.8, 0.72, 0.65):
        if bottom_ <= floor_:
            break
        lay, bottom_, em = layout(rows, sc)
    n_keep = 6
    while bottom_ > floor_ and n_keep >= 2:
        etc = "等" if sep == "：" else " …"
        rows2 = []
        for lab, val in rows:
            names = [x for x in re.split(r"\s*、\s*", val) if x]
            rows2.append((lab, "、".join(names[:n_keep]) + (etc if len(names) > n_keep else "")))
        lay, bottom_, em = layout(rows2, 0.65)
        n_keep -= 1
    items += lay
    if items and max_bottom is not None:
        # lyrics are on screen during the card: move the card up so nothing is covered; if it would leave
        # the top of the picture, the lines also move closer together
        bottom = max(it[2] for it in items) + em * 0.6
        top = min(it[2] for it in items) - 96 * k * 0.6
        lo = 24 * k
        if bottom > max_bottom:
            shift = bottom - max_bottom
            if top - shift >= lo:
                items = [(al, x, yy - shift, t) for al, x, yy, t in items]
            else:
                f_ = (max_bottom - lo) / max(1.0, bottom - top)
                items = [(al, x, lo + (yy - top) * f_, t) for al, x, yy, t in items]
    # JianYing animation: in = slide up 0.8 s (from a little lower, fading in), out = slide up 0.8 s
    # (moving on up, fading out); the card stands still in between
    an, dy = 0.8, 70 * k
    out = []
    for al, x, yy, t in items:
        out.append(f"Dialogue: 7,{ts(0.0)},{ts(an)},Card,,0,0,0,,"
                   f"{{\\an{al}\\move({x:.0f},{yy + dy:.0f},{x:.0f},{yy:.0f},0,{int(an * 1000)})"
                   f"\\fad({int(an * 1000)},0){look}}}{t}")
        out.append(f"Dialogue: 7,{ts(an)},{ts(t1 - an)},Card,,0,0,0,,{{\\an{al}\\pos({x:.0f},{yy:.0f}){look}}}{t}")
        out.append(f"Dialogue: 7,{ts(t1 - an)},{ts(t1)},Card,,0,0,0,,"
                   f"{{\\an{al}\\move({x:.0f},{yy:.0f},{x:.0f},{yy - dy:.0f},0,{int(an * 1000)})"
                   f"\\fad(0,{int(an * 1000)}){look}}}{t}")
    return out


def mmss(t):
    t = max(0, int(round(t)))
    return f"{t // 60}:{t % 60:02d}"


def lyrics_check(rows, L, work, offset=0.0, v=None):
    """Compare the finished timing with where the singer actually sings. Returns report lines."""
    import wave
    import numpy as np
    rep = []
    # 1) lyric rows the AI could not find in the singing at all
    sc = [sum(w["score"] for w in r["words"]) / len(r["words"]) for r in rows if r["words"]]
    # a row the listening AI heard where it is shown counts as found, however soft it is sung
    heard = [bool(r.get("heard")) for r in rows if r["words"]]
    lost = [i + 1 for i, v in enumerate(sc) if v < 0.05 and not heard[i]]
    run, longest = 0, 0
    for i, v_ in enumerate(sc):
        run = run + 1 if v_ < 0.05 and not heard[i] else 0
        longest = max(longest, run)
    # 2) voice activity from the separated vocals
    vf = work / "vocals16k.wav" if work else None
    if v is None and vf and vf.exists():
        with wave.open(str(vf)) as w:
            sr = w.getframerate()
            x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
        hop = sr // 50
        n = len(x) // hop
        e = np.sqrt((x[:n * hop].reshape(n, hop) ** 2).mean(1)) if n else np.zeros(0)
        if n:
            v = e > np.percentile(e, 95) * 0.12
            v = np.convolve(v.astype(float), np.ones(5) / 5, "same") > 0.4
    silent, gaps, end_voice = [], [], None
    if v is not None:
        n = len(v)
        f = lambda t: min(n, max(0, int((t - offset) * 50)))
        for i, l in enumerate(L):
            a_, b_ = f(l["start"]), max(f(l["end"]), f(l["start"]) + 1)
            if b_ <= n and v[a_:b_].mean() < 0.2:
                silent.append(i + 1)
        cover = np.zeros(n, bool)
        for l in L:
            cover[f(l["start"] - 0.3):f(l["end"] + 0.3)] = True
        unc = v & ~cover
        i = 0
        while i < n:
            if unc[i]:
                j = i
                while j < n and unc[j]:
                    j += 1
                if j - i >= 100:
                    gaps.append((i / 50 + offset, (j - i) / 50))
                i = j
            else:
                i += 1
        idx = np.where(v)[0]
        end_voice = idx[-1] / 50 + offset if len(idx) else None
    after_end = [i + 1 for i, l in enumerate(L) if end_voice is not None and l["start"] > end_voice + 2]

    share = len(lost) / max(1, len(sc))
    if len(after_end) >= 3 or longest >= 8 or share >= 0.30:
        rep.append("❌ THE LYRICS PROBABLY DON'T MATCH THIS VERSION OF THE SONG — don't use this video yet")
        if lost:
            rep.append(f"   {len(lost)} of {len(sc)} lyric rows could not be found in the singing (rows {short(lost)}).")
        if after_end:
            rep.append(f"   The singing ends at {mmss(end_voice)}, but {len(after_end)} lines are left over after that.")
        rep.append("   Check the lyrics file against this exact video (solo / remix / live versions,")
        rep.append("   featured artists' verses, repeated choruses), fix it and run again.")
    elif share >= 0.10 or longest >= 4:
        rep.append(f"⚠ SOME LYRIC ROWS COULD NOT BE FOUND IN THE SINGING (rows {short(lost)} of {len(sc)}).")
        rep.append("   Watch those parts: the words may differ from what is sung, or a part may be missing/extra.")
    if gaps:
        rep.append("⚠ SINGING WITH NO LYRICS ON SCREEN — a line may be missing from the lyrics file:")
        rep.append("   at " + ", ".join(f"{mmss(t)} ({d:.0f}s)" for t, d in gaps[:12]))
        rep.append("   (Short ones at the very start or end can be ad-libs — fine to leave.)")
    quiet = [i for i in silent if i not in after_end]
    if quiet:
        rep.append("⚠ LINES SHOWN WHILE NOBODY IS SINGING — check timing of screen lines " + short(quiet))
    if not rep:
        rep.append("✔ Lyrics check passed: every screen line lines up with singing, and no singing is left without lyrics.")
    return rep


def short(nums):
    """1,2,3,7,8 -> '1–3, 7–8'"""
    out, i = [], 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        out.append(str(nums[i]) if i == j else f"{nums[i]}–{nums[j]}")
        i = j + 1
    return ", ".join(out[:12]) + (" …" if len(out) > 12 else "")


AUDIO_EXTS = (".mp3", ".m4a", ".wav", ".aac", ".flac")
INST_WORDS = ("伴奏", "instrumental", "minus one", "minusone", "minus-one", "backing track", "off vocal",
              "off-vocal", "offvocal", "karaoke")
ORIG_WORDS = ("原唱", "vocal", "original")


def companion_audio(video, kind):
    """Find the official instrumental ('inst') or original-singer ('orig') audio next to the video,
    named in Chinese (伴奏 / 原唱) or English (INSTRUMENTAL / VOCAL / ORIGINAL)."""
    folder = Path(video).parent
    for f in sorted(folder.iterdir()):
        if not f.is_file() or f.suffix.lower() not in AUDIO_EXTS or f.name.startswith("."):
            continue
        name = f.stem.lower()
        is_inst = any(w in name for w in INST_WORDS)
        if kind == "inst" and is_inst:
            return f
        if kind == "orig" and not is_inst and any(w in name for w in ORIG_WORDS):
            return f
    return None


def probe_size(video):
    r = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height", "-of", "csv=p=0:s=x", str(video)],
                       env=ENV, capture_output=True, text=True)
    m = re.search(r"(\d+)x(\d+)", r.stdout)
    if not m:
        sys.exit("✖ Couldn't read the video. Is it a normal video file?")
    return int(m.group(1)), int(m.group(2))


def ktv_canvas(W, H, max_height=0):
    """The finished video's size: 16:9 like the team's 1920x1080 SAYATOO screen (a wider or narrower
    picture gets black bars), max_height tall (the Studio always asks 1080). A smaller MV is enlarged to it:
    the lyrics are drawn at the full size, sharp (丁当 - 很爱过, a 448x336 MV: the whole video, lyrics too, was
    598x336 and blurry)."""
    h = int(max_height) if max_height else H
    h -= h % 2
    return int(round(h * 16 / 9 / 2)) * 2, h


def sync_offset(ref, other, seconds=130):
    """How many seconds `other` is late compared with `ref` (negative = early)."""
    import numpy as np
    def load(f):
        r = subprocess.run([FFMPEG, "-v", "error", "-i", str(f), "-t", str(seconds), "-ac", "1", "-ar", "8000",
                            "-f", "f32le", "-"], env=ENV, capture_output=True)
        return np.frombuffer(r.stdout, dtype=np.float32)
    x, y = load(ref), load(other)
    n = 1 << 20
    if len(x) < 8000 or len(y) < 8000:
        return 0.0
    c = np.fft.irfft(np.fft.rfft(x[:n], 2 * n) * np.conj(np.fft.rfft(y[:n], 2 * n)))
    k = int(np.argmax(np.abs(c)))
    if k > n:
        k -= 2 * n
    late = -k / 8000
    return late if abs(late) < 10 else 0.0


def find_sub_box(video, W, H, frames=90, fast=False):
    """Where the music video's own lyrics are: (x, y, w, h) in video pixels, or None.
    Text = sharp edges that keep coming back in the same rows while the picture behind them changes."""
    import numpy as np
    sw = 480
    sh = int(round(H * sw / W / 2)) * 2
    r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                       env=ENV, capture_output=True, text=True)
    try:
        dur = float(r.stdout.strip())
    except ValueError:
        return None
    fps_ = f"fps={frames / max(dur, 1):.5f}"
    raw = b""
    if fast and os.environ.get("RACE_GPU", "1") == "1":
        # the graphics card reads the video and makes it small (a 4K AV1 video: ~18 s instead of ~110 s)
        raw = subprocess.run([FFMPEG, "-v", "error", "-hwaccel", "cuda", "-hwaccel_output_format", "cuda",
                              "-i", str(video), "-vf", f"{fps_},scale_cuda={sw}:{sh},hwdownload,format=nv12,format=gray",
                              "-frames:v", str(frames), "-f", "rawvideo", "-"], env=ENV, capture_output=True).stdout
    if len(raw) // (sw * sh) < 10:
        raw = subprocess.run([FFMPEG, "-v", "error", "-i", str(video), "-vf", f"{fps_},scale={sw}:{sh},format=gray",
                              "-frames:v", str(frames), "-f", "rawvideo", "-"], env=ENV, capture_output=True).stdout
    n = len(raw) // (sw * sh)
    if n < 10:
        return None
    f = np.frombuffer(raw[:n * sw * sh], np.uint8).reshape(n, sh, sw).astype(np.int16)
    edges = (np.abs(np.diff(f, axis=2)) > 60)                      # sharp left/right changes: letters
    P = edges.mean(axis=0)                                          # how often each spot has a sharp edge
    P[P > 0.92] = 0                                                 # always there = logo / frame, not lyrics
    top = int(sh * 0.6)                                             # the video's own lyrics: lower part only
    R = P[top:].mean(axis=1)
    base = float(np.median(R)) + 1e-4
    hot = R > max(base * 3, 0.012)
    # longest block of text rows (small gaps between two lyric lines are bridged)
    best, cur, gap = None, None, 0
    for i, h_ in enumerate(hot):
        if h_:
            cur = [i, i] if cur is None else [cur[0], i]
            gap = 0
        elif cur is not None:
            gap += 1
            if gap > sh // 40:
                if best is None or R[cur[0]:cur[1] + 1].sum() > R[best[0]:best[1] + 1].sum():
                    best = cur
                cur, gap = None, 0
    if cur is not None and (best is None or R[cur[0]:cur[1] + 1].sum() > R[best[0]:best[1] + 1].sum()):
        best = cur
    if best is None:
        return None
    y0, y1 = best[0] + top, best[1] + top
    if (y1 - y0) > sh * 0.22 or (y1 - y0) < 2:
        return None
    C = P[y0:y1 + 1].mean(axis=0)
    cols = np.where(C > C.max() * 0.15)[0]
    if len(cols) == 0:
        return None
    x0, x1 = int(cols.min()), int(cols.max()) + 1
    if (x1 - x0) > sw * 0.92:                                       # edge to edge: scenery, not a lyric line
        return None
    # a little margin all round, then back to video pixels
    py, px = max(3, (y1 - y0) // 2), max(6, sw // 40)
    x0, x1 = max(0, x0 - px), min(sw, x1 + px)
    y0, y1 = max(0, y0 - py), min(sh, y1 + py)
    k = W / sw
    x, y = int(x0 * k) // 2 * 2, int(y0 * k) // 2 * 2
    w, h = min(W - x, int((x1 - x0) * k) // 2 * 2), min(H - y, int((y1 - y0) * k) // 2 * 2)
    return (x, y, w, h) if w >= 16 and h >= 8 else None


def cover_filter(W, H, box=None, frac=0.28):
    """Blur and darken where a music video's own lyrics sit: just that box when it was found,
    otherwise the whole bottom band. The blur fades out softly past the box's edges (no hard rectangle);
    a side on the frame's edge needs no fade."""
    if box:
        x, y, bw, bh = box
    else:
        bh = int(H * frac) // 2 * 2
        x, y, bw = 0, H - bh, W
    f = max(12, min(bw, bh) // 4) // 2 * 2                  # how far the fade reaches past the box
    nx, ny = max(0, x - f), max(0, y - f)
    nw, nh = min(W, x + bw + f) - nx, min(H, y + bh + f) - ny
    nw, nh = nw // 2 * 2, nh // 2 * 2
    fl, ft, fr, fb = x - nx, y - ny, nx + nw - (x + bw), ny + nh - (y + bh)
    ramps = [f"X/{fl}" if fl > 0 else "", f"Y/{ft}" if ft > 0 else "",
             f"(W-1-X)/{fr}" if fr > 0 else "", f"(H-1-Y)/{fb}" if fb > 0 else ""]
    t = "1"
    for r_ in [r_ for r_ in ramps if r_]:
        t = f"min({t}\\,{r_})"
    t = f"clip({t}\\,0\\,1)"
    alpha = f"255*{t}*{t}*(3-2*{t})"                         # smoothstep: no visible edge where the fade starts
    r = max(2, min(max(10, H // 40), nh // 2 - 1, nw // 2 - 1))
    cr = max(1, min(r, nh // 4 - 1, nw // 4 - 1))
    return (f"split[cv0][cv1];color=c=black:s={nw}x{nh}:r=60:d=0.02,format=gray,geq=lum='{alpha}',loop=-1:1[cvm];"
            f"[cv1]crop={nw}:{nh}:{nx}:{ny},boxblur=luma_radius={r}:luma_power=3:"
            f"chroma_radius={cr}:chroma_power=3,eq=brightness=-0.12,format=yuva420p[cvc];[cvc][cvm]alphamerge[cvb];"
            f"[cv0][cvb]overlay={nx}:{ny}:format=auto:shortest=1,format=yuv420p,")


def our_text_rect(work, sub_file, cw, ch, dur):
    """Where OUR lyric lines (with pinyin / romaji) ever appear on the finished screen: (x0, y0, x1, y1) in
    canvas pixels, or None. The subtitles are drawn on a black screen once a second and every lit pixel is
    kept — exact for any size, position or layout (the opening card / title are left out)."""
    import numpy as np
    src = (Path(work) / sub_file).read_text(encoding="utf-8").splitlines()
    keep = [l for l in src if not re.match(r"Dialogue: \d+,[^,]*,[^,]*,(Card|Title),", l)]
    probe = Path(work) / "band_probe.ass"
    probe.write_text("\n".join(keep) + "\n", encoding="utf-8")
    sw = 480
    sh = int(round(ch * sw / cw / 2)) * 2
    raw = subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", f"color=c=black:s={cw}x{ch}:r=1:d={max(1.0, dur):.1f}",
                          "-vf", f"subtitles={probe.name}:fontsdir=fonts,scale={sw}:{sh},format=gray",
                          "-f", "rawvideo", "-"], env=ENV, capture_output=True, cwd=str(work)).stdout
    n = len(raw) // (sw * sh)
    if n < 1:
        return None
    lit = np.zeros((sh, sw), bool)
    for i in range(n):
        lit |= np.frombuffer(raw[i * sw * sh:(i + 1) * sw * sh], np.uint8).reshape(sh, sw) > 24
    ys, xs = np.where(lit)
    if len(ys) == 0:
        return None
    k = cw / sw
    return int(xs.min() * k), int(ys.min() * k), int((xs.max() + 1) * k), int((ys.max() + 1) * k)


def canvas_to_src(rect, W, H, bars, cw, ch):
    """A canvas rectangle back in the music video's own pixels (through the bar crop and the fit)."""
    pw, ph, bx, by = bars if bars else (W, H, 0, 0)
    if abs(pw / ph - cw / ch) > 0.01:
        s = min(cw / pw, ch / ph)
    else:
        s = cw / pw
    ox, oy = (cw - pw * s) / 2, (ch - ph * s) / 2
    x0, y0, x1, y1 = rect
    sx0, sx1 = bx + (x0 - ox) / s, bx + (x1 - ox) / s
    sy0, sy1 = by + (y0 - oy) / s, by + (y1 - oy) / s
    return (max(bx, sx0), max(by, sy0), min(bx + pw, sx1), min(by + ph, sy1))


def video_rate(video):
    r = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate,r_frame_rate",
                        "-of", "csv=p=0", str(video)], env=ENV, capture_output=True, text=True).stdout
    for f_ in re.findall(r"(\d+)/(\d+)", r):
        a_, b_ = int(f_[0]), int(f_[1])
        if a_ and b_ and 5 < a_ / b_ < 121:
            return f"{a_}/{b_}"
    return "30"


def erase_patch(video, work, box, strict=True, hw=True):
    """The music video's own lyrics ERASED (not blurred) inside box (x, y, w, h, video pixels): a small video
    of just that box, laid over the music video when rendering. Each frame: the letters (sharp strokes much
    brighter or darker than what is around them, that stay put for a moment while the picture moves) are
    found, made a little bigger for their edge / glow, and filled in from the picture around them (push-pull
    fill), so the picture between and around the letters stays sharp. Made once and kept in the work folder.
    Returns the patch file, or None."""
    import numpy as np
    import torch
    import torch.nn.functional as F_
    x, y, bw, bh = box
    out = Path(work) / f"erase_{x}_{y}_{bw}_{bh}.mp4"
    try:
        if out.exists() and out.stat().st_size > 1000 and out.stat().st_mtime >= Path(video).stat().st_mtime:
            return out
    except OSError:
        pass
    rate = video_rate(video)
    dev = best_device()
    hw = hw and os.environ.get("RACE_GPU", "1") == "1"
    rd = subprocess.Popen([FFMPEG, "-v", "error", *(["-hwaccel", "cuda"] if hw else []), "-i", str(video),
                           "-vf", f"fps={rate},crop={bw}:{bh}:{x}:{y}",
                           "-pix_fmt", "yuv444p", "-f", "rawvideo", "-"], env=ENV, stdout=subprocess.PIPE)
    tmp = out.with_suffix(".part.mp4")
    enc = subprocess.run([FFMPEG, "-hide_banner", "-encoders"], env=ENV, capture_output=True, text=True).stdout
    vc = ["-c:v", "libx264", "-crf", "12", "-preset", "veryfast"] if "libx264" in enc else ["-c:v", "mpeg4", "-q:v", "2"]
    # the patch carries the music video's own colour tags, else it is laid over with other colours (a darker box)
    tags = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries",
                           "stream=color_range,color_space,color_transfer,color_primaries", "-of", "default=nw=1",
                           str(video)], env=ENV, capture_output=True, text=True).stdout
    tg = dict(l.split("=", 1) for l in tags.splitlines() if "=" in l)
    col = []
    for key, opt in (("color_range", "-color_range"), ("color_space", "-colorspace"),
                     ("color_transfer", "-color_trc"), ("color_primaries", "-color_primaries")):
        val = tg.get(key, "unknown")
        if val not in ("", "unknown", "unspecified", "reserved"):     # untagged video: patch untagged too
            col += [opt, val]
    wr = subprocess.Popen([FFMPEG, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "yuv444p", *col, "-s", f"{bw}x{bh}",
                           "-r", rate, "-i", "-", *vc, "-pix_fmt", "yuv444p" if "libx264" in enc else "yuv420p",
                           *col, str(tmp)], env=ENV, stdin=subprocess.PIPE)
    k = max(1.0, bh / 120)                                   # stroke sizes grow with the picture
    r_loc = max(4, int(round(7 * k)))                        # "around the letter": local average this wide
    grow = max(2, int(round(3 * k)))                         # edge / glow taken with the letter
    close_r = max(1, int(round(2 * k)))                      # gaps inside one designed letter that are closed
    glow = max(4, int(round(8 * k)))                         # how far a soft glow / blur round the letters reaches
    stroke = max(3, int(round(7 * k)))                       # a coloured part wider than this is picture, not a letter
    win = 5                                                 # a letter stays put this many frames (≈0.2 s)
    need = 4

    def local(t):
        return F_.avg_pool2d(F_.pad(t, (r_loc,) * 4, mode="replicate"), 2 * r_loc + 1, 1)

    def grad(t):
        gx = F_.pad((t[..., :, 1:] - t[..., :, :-1]).abs(), (0, 1, 0, 0))
        gy = F_.pad((t[..., 1:, :] - t[..., :-1, :]).abs(), (0, 0, 0, 1))
        return gx + gy

    def letters(rgb):
        g = rgb[:1].float()[None] / 255.0                                   # brightness (Y): 1,1,h,w
        uv = rgb[1:].float()[None] / 255.0 - 0.5                            # colour (U, V): 1,2,h,w
        d = g - local(g)
        duv = (uv - local(uv)).abs().sum(1, keepdim=True)                   # how much more colourful than around
        edge = F_.max_pool2d(((grad(g) > 0.16) | (grad(uv).sum(1, keepdim=True) > 0.14)).float(), 5, 1, 2) > 0
        bright = (d > 0.13) & (g > 0.55) & edge
        dark = (d < -0.18) & (g < 0.35) & edge
        # designed lyrics: coloured letters (red, pink, green ... neither very bright nor very dark)
        colour = ((duv > 0.12) & (uv.abs().sum(1, keepdim=True) > 0.16) & edge).float()
        # ... but only thin strokes: a big coloured part of the picture (a red car, a sky) is not a letter
        wide = F_.max_pool2d(-F_.max_pool2d(-colour, 2 * stroke + 1, 1, stroke), 2 * stroke + 1, 1, stroke)
        colour = (colour > 0) & ~(wide > 0)
        m = (bright | dark | colour).float()
        # a letter's inside, outline and shadow together (a white letter with a red outline: one shape)
        m = -F_.max_pool2d(-F_.max_pool2d(m, 2 * close_r + 1, 1, close_r), 2 * close_r + 1, 1, close_r)
        return m[0, 0] > 0

    def halo(rgb, m):
        """the soft glow / blurred outline round the letters: next to them and still unlike the picture"""
        g = rgb.float()[None] / 255.0
        ring = (F_.max_pool2d(m, 2 * glow + 1, 1, glow) > 0) & ~(m > 0)
        far = F_.max_pool2d(m, 2 * (glow + r_loc) + 1, 1, glow + r_loc) == 0
        base = pushpull(g, far.float())                                     # the picture without the letters
        diff = (g - base).abs()
        soft = grad(g[:, :1]) < 0.06                                        # a glow is smooth; the picture's own detail is not
        return (ring & soft & ((diff[:, :1] > 0.06) | (diff[:, 1:].sum(1, keepdim=True) > 0.05))).float()

    def pushpull(img, known):
        imgs, ws = [img * known], [known]
        while min(imgs[-1].shape[-2:]) > 2:
            imgs.append(F_.avg_pool2d(imgs[-1], 2, ceil_mode=True))
            ws.append(F_.avg_pool2d(ws[-1], 2, ceil_mode=True))
        est = imgs[-1] / ws[-1].clamp(min=1e-6)
        # nothing known in a whole stretch (a big slanted line filling the box): the box's own average colour
        # there, not black (= dark green in YUV)
        tot = known.sum(dim=(-2, -1), keepdim=True)
        avg = (img * known).sum(dim=(-2, -1), keepdim=True) / tot.clamp(min=1e-6)
        avg = torch.where(tot > 0, avg, img.mean(dim=(-2, -1), keepdim=True))
        est = torch.where(ws[-1] > 0, est, avg.expand_as(est))
        for lv in range(len(imgs) - 2, -1, -1):
            up = F_.interpolate(est, size=imgs[lv].shape[-2:], mode="bilinear", align_corners=False)
            a_ = (ws[lv] * 4).clamp(max=1.0) if lv else ws[lv]
            est = imgs[lv] / ws[lv].clamp(min=1e-6) * a_ + up * (1 - a_)
        return est

    fsz = bw * bh * 3
    buf, masks = [], []
    erased = 0
    total = 0

    def flush(i):
        nonlocal erased
        rgb = buf[i]
        st = torch.stack(masks[max(0, i - win // 2):i + win // 2 + 1]).float().sum(0)
        m = (st >= min(need, len(masks[max(0, i - win // 2):i + win // 2 + 1]))) & masks[i]
        if strict and m.float().mean() < 0.002:
            res = rgb
        else:
            m = m[None, None].float()
            if m.sum() > 0:
                try:
                    m = torch.maximum(m, halo(rgb, m))
                except Exception:
                    pass
            m = F_.max_pool2d(m, 2 * grow + 1, 1, grow)
            if m.sum() > 0:
                erased += 1
                img = rgb.float()[None]
                res = pushpull(img, 1 - m)[0]
                res = torch.where(m[0].bool().expand_as(res), res, img[0]).round().clamp(0, 255).byte()
            else:
                res = rgb
        wr.stdin.write(res.contiguous().cpu().numpy().tobytes())

    with torch.no_grad():
        done = 0
        while True:
            b = rd.stdout.read(fsz)
            if len(b) < fsz:
                break
            t_ = torch.from_numpy(np.frombuffer(b, np.uint8).reshape(3, bh, bw).copy()).to(dev)
            buf.append(t_)
            masks.append(letters(t_))
            total += 1
            if len(buf) > win // 2:
                flush(len(buf) - 1 - win // 2)
                done += 1
                if len(buf) > win:
                    buf.pop(0)
                    masks.pop(0)
        start = len(buf) - (total - done)
        for i in range(max(0, start), len(buf)):
            flush(i)
    rd.wait()
    wr.stdin.close()
    wr.wait()
    if wr.returncode != 0 or total == 0:
        tmp.unlink(missing_ok=True)
        return erase_patch(video, work, box, strict, hw=False) if hw else None
    tmp.replace(out)
    print(f"  The video's own lyrics erased in {erased} of {total} frames")
    return out


def erase_box(video, work, sub_file, W, H, bars, cw, ch, asked=False):
    """The music video's own lyrics that OUR two lines would sit on: their box (video pixels) to erase, or None.
    Checked for every song (asked = the "video has its own lyrics" tick: then the box is searched more
    willingly). Lyrics of the music video elsewhere on the screen are left alone."""
    if os.environ.get("RACE_ERASE", "1") != "1":
        return None
    try:
        dur = float(subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                    str(video)], env=ENV, capture_output=True, text=True).stdout.strip())
        ours = our_text_rect(work, sub_file, cw, ch, dur)
        if not ours:
            return None
        # a little room around our lines: the video's own lyrics right against them (FUJI, MILI - BIRTHDAY KID:
        # 8 px under our lower line) are just as much in the way
        m_ = round(ch * 0.03)
        ours = (ours[0] - m_, ours[1] - m_, ours[2] + m_, ours[3] + m_)
        sx0, sy0, sx1, sy1 = canvas_to_src(ours, W, H, bars, cw, ch)
        box = find_sub_box(video, W, H, fast=True)
    except Exception as ex:
        print(f"  (couldn't check the video's own lyrics: {ex})")
        return None
    if not box:
        if asked:
            print("  Couldn't find the video's own lyrics: left as they are")
        return None
    x, y, bw, bh = box
    # only where it is still in the picture (black bars are cut off anyway)
    px0, py0, pw_, ph_ = (bars[2], bars[3], bars[0], bars[1]) if bars else (0, 0, W, H)
    if y + bh <= py0 or y >= py0 + ph_:
        return None
    over_y = min(y + bh, sy1) - max(y, sy0)
    over_x = min(x + bw, sx1) - max(x, sx0)
    if over_y <= 0 or over_x <= 0:
        print(f"  The video has its own lyrics ({bw}x{bh} at {x},{y}) but not under our lines: left as they are")
        return None
    return box


def detect_logos(video, W, H, bars=None, n=24, sw=480, cell=8):
    """Logos burned into the music video (a TV channel's, a label's: AKADEMI FANTASIA top left in HAZAMA AF9):
    places that look the same in (nearly) every moment of the song, with sharp edges, while the picture
    moves. Our own department logo is put on afterwards, so it is never one of these. Boxes (x, y, w, h)
    in video pixels; [] for a still / slow video or with RACE_BLUR_LOGOS=0. (the team asked, Dec 2026)"""
    import numpy as np
    if os.environ.get("RACE_BLUR_LOGOS", "1") != "1":
        return []
    bw, bh, bx, by = bars if bars else (W, H, 0, 0)
    dur = float(subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(video)], env=ENV, capture_output=True, text=True).stdout.strip())
    sh = max(2, int(round(sw * bh / bw / 2)) * 2)
    fr = []
    for k in range(n):
        t = dur * (0.08 + 0.84 * k / (n - 1))
        r = subprocess.run([FFMPEG, "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1", "-vf",
                            f"crop={bw}:{bh}:{bx}:{by},scale={sw}:{sh},format=gray", "-f", "rawvideo", "-"],
                           env=ENV, capture_output=True)
        if len(r.stdout) == sw * sh:
            fr.append(np.frombuffer(r.stdout, np.uint8).reshape(sh, sw))
    if len(fr) < 12:
        return []
    F = np.stack(fr).astype(np.float32)
    std = F.std(axis=0)
    if np.median(std) < 15:
        return []                                       # a still picture / lyric video: everything is "static"
    g = np.maximum(np.abs(np.diff(F, axis=2, prepend=F[:, :, :1])), np.abs(np.diff(F, axis=1, prepend=F[:, :1, :])))
    stat = ((g > 25).mean(axis=0) >= 0.7) & (std < 25)  # an edge in 70 % of the moments, hardly changing
    gh, gw = sh // cell, sw // cell
    on = stat[:gh * cell, :gw * cell].reshape(gh, cell, gw, cell).mean(axis=(1, 3)) >= 0.06
    seen = np.zeros_like(on)
    kx, ky = bw / sw, bh / sh
    boxes = []
    for y in range(gh):
        for x in range(gw):
            if not on[y, x] or seen[y, x]:
                continue
            st, pts = [(y, x)], []
            seen[y, x] = True
            while st:
                a_, b_ = st.pop()
                pts.append((a_, b_))
                for p_ in range(a_ - 1, a_ + 2):
                    for q_ in range(b_ - 1, b_ + 2):
                        if 0 <= p_ < gh and 0 <= q_ < gw and on[p_, q_] and not seen[p_, q_]:
                            seen[p_, q_] = True
                            st.append((p_, q_))
            ys, xs = [p_[0] for p_ in pts], [p_[1] for p_ in pts]
            cx0, cy0, cw_, ch_ = min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
            if len(pts) < 4 or cw_ < 3 or ch_ < 3:
                continue                                # a speck or the line of a picture edge
            if cw_ > gw * 0.4 or ch_ > gh * 0.3 or cw_ * ch_ > gw * gh * 0.08:
                continue                                # too big for a logo: part of a still scene
            mx, my = (cx0 + cw_ / 2) / gw, (cy0 + ch_ / 2) / gh
            if 0.3 < mx < 0.7 and 0.3 < my < 0.7:
                continue                                # logos sit at the edges / corners, not in the middle
            pad = 6
            x0 = max(0, int(cx0 * cell * kx) - pad + bx)
            y0 = max(0, int(cy0 * cell * ky) - pad + by)
            x1 = min(bx + bw, int((cx0 + cw_) * cell * kx) + pad + bx)
            y1 = min(by + bh, int((cy0 + ch_) * cell * ky) + pad + by)
            boxes.append((x0 // 2 * 2, y0 // 2 * 2, (x1 - x0) // 2 * 2, (y1 - y0) // 2 * 2))
    return boxes


def logo_blur_filter(boxes, H, tag="lb"):
    """Blur (not darken) each box: the music video's own logos."""
    f = ""
    for i, (x, y, w, h) in enumerate(boxes):
        i = f"{tag}{i}"
        r = max(2, min(max(8, H // 50), h // 2 - 1, w // 2 - 1))
        cr = max(1, min(r, h // 4 - 1, w // 4 - 1))
        f += (f"split[{i}a][{i}b];[{i}b]crop={w}:{h}:{x}:{y},boxblur=luma_radius={r}:luma_power=3:"
              f"chroma_radius={cr}:chroma_power=3[{i}c];[{i}a][{i}c]overlay={x}:{y},")
    return f


def detect_bars(video, W, H):
    """The picture inside black bars burned into the video (letterbox / pillarbox): (w, h, x, y), or None.
    Each row / column is judged over 12 moments of the song: a black bar stays mostly black in EVERY
    moment — also when the music video writes its own lyrics in it (white words on the bar: still a bar,
    it is cut off and the blurred fill goes there) — while the picture is bright somewhere at least once,
    so a dark scene is never cut.  Falls back to the older cropdetect check if this fails."""
    if os.environ.get("RACE_BARS_OLD") != "1":
        try:
            r_ = detect_bars_rows(video, W, H)
            return r_
        except Exception as ex:
            print(f"  (black-bar check fell back to the simple one: {ex})")
    return detect_bars_crop(video, W, H)


def detect_bars_rows(video, W, H, n=12, sw=320):
    import numpy as np
    detect_bars_rows.blur_strip = None                            # (y, h) in video pixels, see below
    detect_bars_rows.text_band = False
    dur = float(subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(video)], env=ENV, capture_output=True, text=True).stdout.strip())
    sh = max(2, int(round(sw * H / W / 2)) * 2)
    frames = []
    for k in range(n):
        t = dur * (0.06 + 0.88 * k / (n - 1))
        r = subprocess.run([FFMPEG, "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                            "-vf", f"scale={sw}:{sh},format=gray", "-f", "rawvideo", "-"],
                           env=ENV, capture_output=True)
        if len(r.stdout) == sw * sh:
            frames.append(np.frombuffer(r.stdout, np.uint8).reshape(sh, sw))
    if len(frames) < 4:
        raise RuntimeError("could not read the video")
    F = np.stack(frames).astype(np.float32)
    lit = F > 40                                                  # not black
    # share of lit pixels in each row / column, in each moment; a bar: under 45 % lit in (nearly) every moment
    rows = np.percentile(lit.mean(axis=2), 90, axis=0)            # per row: lit share in its brighter moments
    cols = np.percentile(lit.mean(axis=1), 90, axis=0)
    def run_from(edge_vals):
        k = 0
        while k < len(edge_vals) and edge_vals[k] < 0.45:
            k += 1
        return k
    top, bot = run_from(rows), run_from(rows[::-1])
    lef, rig = run_from(cols), run_from(cols[::-1])
    # a black band at the top / bottom with words of the TV channel on it (HAZAMA AF9 - CINTA TERAGUNG: a
    # facebook address above, a ringtone advert below, white on black, half lit): it ends at a row that is
    # black in every moment, and between that row and the edge every row is mostly black ground. The words
    # band is cut off too and the blurred fill goes there (the team asked, Dec 2026)
    if os.environ.get("RACE_TEXT_BARS", "1") == "1":
        dark = np.median((~lit).mean(axis=2), axis=0)                  # per row: share of black, usually
        def band_to(order):
            k_best, lim = 0, int(sh * 0.25)
            for j, i in enumerate(order[:lim]):
                if dark[i] < 0.4:
                    break                                              # picture: the band can't go past it
                if rows[i] < 0.2:
                    k_best = j + 1                                     # a black dividing row: band to here
            return k_best
        idx = np.arange(sh)
        t2, b2 = max(top, band_to(idx)), max(bot, band_to(idx[::-1]))
        if (t2, b2) != (top, bot) and t2 + b2 <= sh * 0.35:
            print("  Black bars with words on them: cut off too")
            detect_bars_rows.text_band = True
            if b2 > bot:
                # the band's first line of words often sits half on the picture ("Muat turun Lagu ..." above
                # the bar): a strip one line of words high just above the cut is blurred (the team's choice)
                lines_ = [i for i in range(sh - b2, sh) if rows[i] >= 0.2 and (i == sh - b2 or rows[i - 1] < 0.2)]
                pitch = int(np.median(np.diff(lines_))) if len(lines_) >= 2 else 0
                if 0 < pitch <= sh * 0.08:
                    ky_ = H / sh
                    y1_ = int((sh - b2) * ky_) + 2
                    hh_ = int(pitch * ky_) + 4
                    detect_bars_rows.blur_strip = (max(0, y1_ - hh_) // 2 * 2, hh_ // 2 * 2)
            top, bot = t2, b2
    if top + bot >= sh * 0.7 or lef + rig >= sw * 0.7:
        return None                                               # (nearly) all dark: leave it alone
    # only real bars (at least 2 % of the height / width), back in video pixels, a hair inside the picture
    ky, kx = H / sh, W / sw
    y0 = int(top * ky) + 2 if top >= sh * 0.02 else 0
    y1 = H - (int(bot * ky) + 2) if bot >= sh * 0.02 else H
    x0 = int(lef * kx) + 2 if lef >= sw * 0.02 else 0
    x1 = W - (int(rig * kx) + 2) if rig >= sw * 0.02 else W
    w, h = (x1 - x0) // 2 * 2, (y1 - y0) // 2 * 2
    if (w >= W - 8 and h >= H - 8) or w < W * 0.4 or h < H * 0.3:
        return None
    return w, h, x0 // 2 * 2, y0 // 2 * 2


def detect_bars_crop(video, W, H):
    """(older check) cropdetect in 6 places of the song; the largest picture seen wins."""
    dur = 0.0
    try:
        r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                           env=ENV, capture_output=True, text=True)
        dur = float(r.stdout.strip())
    except Exception:
        pass
    boxes = []
    for f in (0.12, 0.25, 0.4, 0.55, 0.7, 0.85):
        r = subprocess.run([FFMPEG, "-hide_banner", "-ss", f"{max(0.0, dur * f):.1f}", "-i", str(video), "-t", "2",
                            "-vf", "cropdetect=limit=24:round=2:reset=0", "-an", "-f", "null", "-"],
                           env=ENV, capture_output=True, text=True, errors="ignore")
        m = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", r.stderr)
        if m:
            boxes.append(tuple(map(int, m[-1])))
    if not boxes:
        return None
    x0 = min(b[2] for b in boxes)
    y0 = min(b[3] for b in boxes)
    x1 = max(b[2] + b[0] for b in boxes)
    y1 = max(b[3] + b[1] for b in boxes)
    w, h = (x1 - x0) // 2 * 2, (y1 - y0) // 2 * 2
    if w < W * 0.5 or h < H * 0.5 or (w >= W - 8 and h >= H - 8):
        return None                                   # no bars (or something odd: leave the picture alone)
    return w, h, x0, y0


def logo_animation(work, lg, lw, cycle=40):
    """One 40 s cycle of the logo as the team animates it in JianYing, made once per size and saved:
    shown 30 s — in: one full turn into place over 5 s while fading in, out: one full turn over 5 s while
    fading away — then 10 s gone. Opacity 30 %."""
    # (v2: transparent background while turning — "c=none" left scraps of earlier frames: a jagged line right of
    # the headphones that stayed for the whole song)
    out = Path(work) / f"logo_anim2_{lw}.mov"
    try:
        if out.exists() and out.stat().st_mtime >= Path(lg).stat().st_mtime and out.stat().st_size > 1000:
            return out
        m = f"mod(t,{cycle})"
        ang = f"if(lt({m},5),-2*PI*(1-{m}/5),if(lt({m},25),0,if(lt({m},30),2*PI*({m}-25)/5,0)))"
        M = f"mod(T,{cycle})"
        vis = f"if(lt({M},5),{M}/5,if(lt({M},25),1,if(lt({M},30),(30-{M})/5,0)))"
        vf = (f"format=rgba,scale={lw}:-1:flags=lanczos,rotate=a='{ang}':ow='hypot(iw,ih)':oh='ow':c=black@0,"
              f"geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='alpha(X,Y)*0.30*{vis}'")
        subprocess.run([FFMPEG, "-y", "-v", "error", "-loop", "1", "-framerate", "25", "-t", str(cycle),
                        "-i", str(lg), "-vf", vf, "-c:v", "qtrle", "-pix_fmt", "argb", str(out)],
                       env=ENV, check=True, capture_output=True)
        return out
    except Exception as ex:
        print(f"  (logo animation could not be made, showing the logo still: {ex})")
        return None


def logo_file():
    """The department logo: ProjectRace/branding/logo.* first, else the one on the Desktop."""
    for p in sorted((HERE / "branding").glob("logo.*")) if (HERE / "branding").exists() else []:
        return p
    p = Path.home() / "Desktop" / "做歌LOGO" / "department logo.tif"
    return p if p.exists() else None


def logo_id():
    """A short fingerprint of the logo now used: kept with each song, so a remake can tell the logo changed."""
    lg = logo_file()
    return hashlib.sha1(Path(lg).read_bytes()).hexdigest()[:10] if lg else ""


def clean_ass(work, sub_file="lyrics.ass", name="card_only.ass"):
    """The same subtitles with only the opening card (and title) — no lyrics — for the background video."""
    src = (Path(work) / sub_file).read_text(encoding="utf-8").splitlines()
    keep = [l for l in src if not l.startswith("Dialogue:") or re.match(r"Dialogue: \d+,[^,]*,[^,]*,(Card|Title),", l)]
    (Path(work) / name).write_text("\n".join(keep) + "\n", encoding="utf-8")
    return name


def render(video, work, audio_mode, inst, orig, out_path, inst_late=0.0, orig_late=0.0, cover=False, max_height=0,
           sub_file="lyrics.ass", no_logo=False, clean_out=None, trim_end=None, trim_start=None, boost="",
           video_text="blur"):
    """clean_out: also write a second video in the same pass — opening card + logo, 1920x1080, black bars
    blurred, but NO lyrics — for the team to put their own corrected .kas on in 卡拉字幕精灵.
    trim_start: the music video's start that is not the song is cut off (every input starts that much later;
    the lyrics are already timed for the shorter video)."""
    step("Rendering the karaoke video" + (" (and the version without lyrics)" if clean_out else ""))
    enc = subprocess.run([FFMPEG, "-hide_banner", "-encoders"], env=ENV, capture_output=True, text=True).stdout
    cpu_codec = ["-c:v", "libx264", "-crf", "18", "-preset", "medium"] if "libx264" in enc \
        else ["-c:v", "h264_videotoolbox", "-b:v", "8M"]
    vcodec = gpu_codec(enc) or cpu_codec
    ts = float(trim_start or 0.0)
    cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-stats",
           *(["-ss", f"{ts:.3f}"] if ts else []), "-i", Path(video).resolve()]
    if ts:
        print(f"  Start before the song cut off: the video starts at {mmss(ts)} of the music video")

    def add_input(path, late):
        late = late + ts                          # (the audio starts where the shorter video starts)
        if late > 0.005:
            cmd.extend(["-ss", f"{late:.4f}"])
        cmd.extend(["-i", Path(path).resolve()])
        return (f"adelay={int(round(-late * 1000))}:all=1," if late < -0.005 else "") + boost

    di = add_input(inst, inst_late)
    do = add_input(orig, orig_late)
    sub = f"subtitles={sub_file}:fontsdir=fonts"
    mono = "pan=mono|c0=0.5*c0+0.5*c1"
    pre = ""
    W, H = probe_size(video)
    cw, ch = ktv_canvas(W, H, max_height)
    # every video 1920x1080 (16:9): black bars burned into the video are cut off, and wherever the picture
    # doesn't fill the frame, a blurred, enlarged copy of the video fills it (no black bars)
    bars = detect_bars(video, W, H) if os.environ.get("RACE_NO_BARS") != "1" else None
    # the music video's own lyrics under OUR two lines (others are left alone): video_text "blur" (the default)
    # blurs them, "remove" erases them (fills the letters in from the picture around them, on the graphics card:
    # slower), "keep" leaves them as they are
    patch = None
    box = erase_box(video, work, sub_file, W, H, bars, cw, ch, asked=cover) if video_text != "keep" else None
    if box:
        # room round the found box: designed lyrics (slanted, glowing, a shadow) reach past it, and the
        # picture there is what the letters are filled in from
        mx, my = max(16, box[3] // 3) // 2 * 2, max(16, box[3] // 3) // 2 * 2
        x0_, y0_ = max(0, box[0] - mx), max(0, box[1] - my)
        box = (x0_, y0_, min(W - x0_, box[2] + 2 * mx) // 2 * 2, min(H - y0_, box[3] + 2 * my) // 2 * 2)
    if box and video_text != "remove":
        print(f"  Blurring the video's own lyrics under our lines: {box[2]}x{box[3]} at ({box[0]},{box[1]})")
        pre = cover_filter(W, H, box)
    elif box:
        print(f"  Erasing the video's own lyrics under our lines: {box[2]}x{box[3]} at ({box[0]},{box[1]})")
        try:
            patch = erase_patch(video, work, box)
        except Exception as ex:
            print(f"  (couldn't erase them: {ex})")
        if not patch:
            pre = cover_filter(W, H, box)                 # couldn't erase them: blurred instead
    pw, ph = W, H
    if bars:
        pw, ph = bars[0], bars[1]
        strip = getattr(detect_bars_rows, "blur_strip", None)
        if strip and bars[3] < strip[0] < bars[3] + bars[1]:
            pre += logo_blur_filter([(bars[2], strip[0], bars[0], min(strip[1], bars[3] + bars[1] - strip[0]) // 2 * 2)],
                                    H, tag="bs")
            print(f"  The bar's words on the picture's lowest {strip[1]} px: blurred")
    logos = []
    if os.environ.get("RACE_NO_BARS") != "1":         # (the (无字幕) video has our own logo in it: never there)
        try:
            logos = detect_logos(video, W, H, bars)
        except Exception as ex:
            print(f"  (logo check skipped: {ex})")
    if logos:
        pre += logo_blur_filter(logos, H)
        print(f"  The music video's own logo(s) blurred: " + ", ".join(f"{w}x{h} at ({x},{y})" for x, y, w, h in logos))
    if bars:
        pre += f"crop={bars[0]}:{bars[1]}:{bars[2]}:{bars[3]},"
        print(f"  Black bars cut off: picture {bars[0]}x{bars[1]} of {W}x{H}")
    sharp = sharpen_filter(pw, ph, cw, ch)
    if abs(pw / ph - cw / ch) > 0.01:
        pre += (f"split[fa][fb];[fa]scale={cw}:{ch}:force_original_aspect_ratio=increase,crop={cw}:{ch},"
                # not darkened: a dark scene's blurred fill already looks almost like a black bar (SELESA)
                f"gblur=sigma={max(20, round(ch / 27))},eq=brightness=0.04:saturation=1.15[fbg];"
                f"[fb]scale={cw}:{ch}:force_original_aspect_ratio=decrease:flags=lanczos{sharp}[ffg];"
                f"[fbg][ffg]overlay=(W-w)/2:(H-h)/2,setsar=1,")
    elif (pw, ph) != (cw, ch):
        pre += f"scale={cw}:{ch}:flags=lanczos{sharp},setsar=1,"
    lg = logo_file() if not no_logo else None
    if lg:
        # department logo as placed in JianYing: position 1320 / -700 (JianYing counts 2 units a pixel from the
        # middle: 660 px right, 350 px down on 1920x1080), size 20, opacity 30
        k = ch / 1080
        # JianYing "size 20": the picture is first fitted to the whole frame, then 20 % of that
        # (the team's logo: 299 x 216 px on 1920x1080)
        try:
            gw, gh = probe_size(lg)
        except SystemExit:
            gw, gh = 227, 164
        lw = round(gw * min(cw / gw, ch / gh) * 0.20) // 2 * 2
        cx, cy = cw / 2 + 660 * k, ch / 2 + 350 * k
        anim = logo_animation(work, lg, lw)
        if anim:
            # the 40 s logo cycle (made once, see logo_animation) repeated for the whole song
            cmd.extend(["-stream_loop", "-1", "-i", Path(anim).resolve()])
            lgf = "[3:v]format=rgba[lg];"
        else:
            cmd.extend(["-i", Path(lg).resolve()])
            lgf = f"[3:v]format=rgba,scale={lw}:-1:flags=lanczos,colorchannelmixer=aa=0.30[lg];"
    if patch:
        # the erased box, laid over the music video before anything else (same start as the video)
        pidx = 4 if lg else 3
        cmd.extend([*(["-ss", f"{ts:.3f}"] if ts else []), "-i", Path(patch).resolve()])
        pre = f"[{pidx}:v]overlay={box[0]}:{box[1]}:eof_action=pass:format=auto," + pre
    if lg:
        vchain = (f"{lgf}[0:v]{pre}null[base];[base][lg]overlay=x={cx:.0f}-w/2:y={cy:.0f}-h/2:format=auto:"
                  f"shortest=1,")
    else:
        vchain = f"[0:v]{pre}"
    if clean_out:
        csub = f"subtitles={clean_ass(work, sub_file)}:fontsdir=fonts"
        fc = f"{vchain}split[vs][vcl];[vs]{sub}[v];[vcl]{csub}[vc];"
    else:
        fc = f"{vchain}{sub}[v];"
    if audio_mode.startswith("ktv"):
        # one stereo track: one side instrumental, the other the original singer (KTV-style switching)
        l, r = ("[i]", "[o]") if audio_mode == "ktv" else ("[o]", "[i]")
        fc += (f"[1:a]{di}{mono}[i];[2:a]{do}{mono}[o];"
               f"{l}{r}join=inputs=2:channel_layout=stereo:map=0.0-FL|1.0-FR[a]")
        maps = ["-map", "[v]", "-map", "[a]"]
    elif audio_mode == "tracks":
        # two full stereo tracks: Track 1 = original singer (原唱), Track 2 = music only (伴奏)
        fc += f"[2:a]{do}anull[o];[1:a]{di}anull[i]"
        maps = ["-map", "[v]", "-map", "[o]", "-map", "[i]",
                "-metadata:s:a:0", "title=Track 1 - Vocal (原唱)", "-metadata:s:a:1", "title=Track 2 - Instrumental (伴奏)",
                "-disposition:a:0", "default", "-disposition:a:1", "0"]
    elif audio_mode == "both":
        fc += f"[1:a]{di}anull[i];[2:a]{do}anull[o]"
        maps = ["-map", "[v]", "-map", "[i]", "-map", "[o]",
                "-metadata:s:a:0", "title=Instrumental", "-metadata:s:a:1", "title=With vocals",
                "-disposition:a:0", "default", "-disposition:a:1", "0"]
    elif audio_mode == "instrumental":
        fc += f"[1:a]{di}anull[i]"
        maps = ["-map", "[v]", "-map", "[i]"]
    else:
        fc += f"[2:a]{do}anull[o]"
        maps = ["-map", "[v]", "-map", "[o]"]
    if clean_out:
        # the version without lyrics: the same two tracks — Track 1 vocal (原唱), Track 2 instrumental (伴奏)
        fc += f";[2:a]{do}anull[oc];[1:a]{di}anull[ic]"
    # the music video's outro after the song (credits, story scenes) cut off: both videos end there
    tlim = ["-t", f"{trim_end:.2f}"] if trim_end else []
    if trim_end:
        print(f"  Ending after the song cut off: the video ends at {mmss(trim_end)}")
    cmd += ["-filter_complex", fc, *maps, *vcodec, "-pix_fmt", "yuv420p", *tlim,
            "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", Path(out_path).resolve()]
    if clean_out:
        cmd += ["-map", "[vc]", "-map", "[oc]", "-map", "[ic]",
                "-metadata:s:a:0", "title=Track 1 - Vocal (原唱)", "-metadata:s:a:1", "title=Track 2 - Instrumental (伴奏)",
                "-disposition:a:0", "default", "-disposition:a:1", "0",
                *vcodec, "-pix_fmt", "yuv420p", *tlim, "-c:a", "aac", "-b:a", "192k",
                "-shortest", "-movflags", "+faststart", Path(clean_out).resolve()]
    if vcodec is not cpu_codec:
        print("  Making the video with the graphics card (NVIDIA)")
        r = subprocess.run([str(c) for c in cmd], env=ENV, cwd=str(work))
        if r.returncode == 0:
            return
        print("  (graphics card could not make the video — making it the usual way instead)")
        cmd = swap_codec(cmd, vcodec, cpu_codec)
    run(cmd, "Rendering", cwd=str(work))


def swap_codec(cmd, old, new):
    """The same ffmpeg command with every video-codec block `old` replaced by `new`."""
    out, i, n = [], 0, len(old)
    while i < len(cmd):
        if cmd[i:i + n] == old:
            out += new
            i += n
        else:
            out.append(cmd[i])
            i += 1
    return out


_GPU_OK = None


def gpu_codec(enc):
    """NVIDIA's video encoder (much faster than the processor, same look at this quality), when this PC has
    a working one; None otherwise (or RACE_GPU=0). Checked once with a tiny test encode."""
    global _GPU_OK
    if os.environ.get("RACE_GPU", "1") != "1" or "h264_nvenc" not in enc:
        return None
    if _GPU_OK is None:
        try:
            r = subprocess.run([FFMPEG, "-hide_banner", "-v", "error", "-f", "lavfi", "-i",
                                "color=c=black:s=640x360:d=0.2", "-c:v", "h264_nvenc", "-f", "null", "-"],
                               env=ENV, capture_output=True, timeout=30)
            _GPU_OK = r.returncode == 0
        except Exception:
            _GPU_OK = False
    if not _GPU_OK:
        return None
    return ["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", os.environ.get("RACE_CQ", "23"), "-b:v", "0",
            "-maxrate", "25M", "-bufsize", "50M", "-spatial-aq", "1", "-temporal-aq", "1", "-profile:v", "high"]


def render_with_audio(a, video, work, audio, inst, out_path, sub_file="lyrics.ass", clean_out=None):
    """Pick the audio sources (official 伴奏 / 原唱 files next to the video win) and render."""
    inst_src, orig_src, il, ol_ = choose_audio(a, video, audio, inst)
    render(video, work, a.audio, inst_src, orig_src, out_path, il, ol_, a.cover_subs, a.max_height, sub_file,
           no_logo=getattr(a, "no_logo", False), clean_out=clean_out, trim_end=getattr(a, "trim_end", None),
           trim_start=getattr(a, "trim_start", None), boost=audio_boost(a, orig_src),
           video_text=getattr(a, "video_text", None) or "blur")


def choose_audio(a, video, audio, inst):
    """(instrumental, original singer, their lateness in s). Official 伴奏 / 原唱 files next to the video win."""
    if getattr(a, "_audio_choice", None):
        return a._audio_choice
    inst_src, orig_src, il, ol_ = inst, audio, 0.0, 0.0
    # official audio next to the video is used automatically, whatever started this run
    if not a.instrumental_file:
        f_ = companion_audio(video, "inst")
        a.instrumental_file = str(f_) if f_ else None
    if not a.original_file:
        f_ = companion_audio(video, "orig")
        if f_ and (not a.audio_file or Path(a.audio_file).resolve() != f_.resolve()):
            a.original_file = str(f_)
    for flag, label in ((a.instrumental_file, "instrumental"), (a.original_file, "original")):
        if flag:
            fp = Path(flag).expanduser()
            if not fp.exists():
                sys.exit(f"✖ {label.capitalize()} file not found: {fp}")
            late = sync_offset(audio, fp)
            print(f"  Using your {label} file ({fp.name}), lined up by {late:+.3f}s")
            if label == "instrumental":
                inst_src, il = fp, late
            else:
                orig_src, ol_ = fp, late
    a._audio_choice = (inst_src, orig_src, il, ol_)
    return a._audio_choice


# a quiet song is made louder, to about the level of the team's other songs (they measure -10 to -15 LUFS;
# some music videos come in at -20 or less). Songs already loud enough are left exactly as they are.
LOUD_TARGET = float(os.environ.get("RACE_LOUD_TARGET", "-13"))     # LUFS
LOUD_QUIET = float(os.environ.get("RACE_LOUD_QUIET", "-15"))       # quieter than this: made louder
_LIMITER = None


def loudness(path):
    """The whole song's loudness (LUFS, EBU R128), or None when it cannot be measured."""
    try:
        r = subprocess.run([FFMPEG, "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af", "ebur128",
                            "-f", "null", "-"], env=ENV, capture_output=True, text=True, timeout=600,
                           encoding="utf-8", errors="replace")
        m = re.findall(r"I:\s*(-?[\d.]+)\s*LUFS", r.stderr)
        return float(m[-1]) if m else None
    except Exception:
        return None


def audio_boost(a, orig_src):
    """The ffmpeg filter that makes a quiet song louder ("" when it is loud enough). The same boost goes on
    the original singer and the instrumental, so the two stay alike; a limiter keeps the peaks from clipping."""
    if getattr(a, "_boost", None) is not None:
        return a._boost
    global _LIMITER
    a._boost = ""
    if os.environ.get("RACE_LOUD", "1") != "1":
        return a._boost
    lu = loudness(orig_src)
    if lu is None or lu >= LOUD_QUIET:
        if lu is not None:
            print(f"  Song loudness {lu:.1f} LUFS: kept as it is")
        return a._boost
    gain = min(LOUD_TARGET - lu, 15.0)
    if _LIMITER is None:
        h = subprocess.run([FFMPEG, "-hide_banner", "-h", "filter=alimiter"], env=ENV, capture_output=True,
                           text=True).stdout
        _LIMITER = ":latency=1" if "latency" in h else ""
    a._boost = f"volume={gain:.1f}dB,alimiter=limit=0.89:attack=5:release=50:level=0{_LIMITER},"
    print(f"  Quiet song ({lu:.1f} LUFS): made {gain:.1f} dB louder, like the other songs")
    return a._boost


# ---------------------------------------------------------------- KTV delivery files (.kas + 1/2 mp3)
# Same format as the songs delivered by hand: <name>.kas (卡拉字幕精灵 lyric file, timed word by word),
# <name> - 1.mp3 = original singer (mono, 48 kHz, 256k), <name> - 2.mp3 = music only (stereo, 44.1 kHz, 320k).
KAS_AUDIO = {"1": ("orig", ["-ac", "1", "-ar", "48000", "-b:a", "256k"]),
             "2": ("inst", ["-ac", "2", "-ar", "44100", "-b:a", "320k"])}


def kas_name(path):
    """Never overwrite a .kas someone made or touched up by hand: use '<name> (auto).kas' instead.
    A .kas Project Race wrote carries a "project_race" key (the editor drops it when saving)."""
    p = Path(path)
    if p.exists():
        try:
            if "project_race" in json.loads(p.read_text(encoding="utf-8-sig")):
                return p
        except Exception:
            pass
        return p.with_name(f"{p.stem} (auto){p.suffix}")
    return p


def thai_kas_units(units):
    """Join Thai letter clusters into whole syllables (one .kas element and one romanization each),
    timed from the first cluster's start to the last one's end."""
    out, k = [], 0
    while k < len(units):
        if not THAI_RE.search(units[k][0]):
            out.append(units[k])
            k += 1
            continue
        m = k                                          # a run of Thai clusters with no space between
        while m < len(units) and THAI_RE.search(units[m][0]) and (m == k or not units[m - 1][3]):
            m += 1
        run = units[k:m]
        text = "".join(u[0] for u in run)
        bounds, o = set(), 0
        for syl in thai_syllables(text):
            bounds.add(o)
            o += len(syl)
        o = 0
        for u in run:
            if out and o and o not in bounds:          # inside the previous syllable: join it
                t, s, e, _ = out[-1]
                out[-1] = (t + u[0], s, u[2], u[3])
            else:
                out.append(u)
            o += len(u[0])
        k = m
    return out


def kas_units(w, row_start):
    """One .kas element per word; Chinese/Japanese words become one element per character."""
    txt = w["text"].strip()
    s, e = int(round(w["start"] * 1000)), int(round(w["end"] * 1000))
    chars = [c for c in txt if not c.isspace()]
    if len(chars) > 1 and all(is_cluster_char(c) for c in chars) and not THAI_RE.search(txt):
        # (Thai stays whole: its vowels and tone marks are separate characters; build_kas joins syllables)
        step_ = (e - s) / len(chars)
        return [(c, int(round(s + i * step_)), int(round(s + (i + 1) * step_))) for i, c in enumerate(chars)]
    # (off: the team keeps every word whole in the .kas; the syllable times are used inside Project Race for
    # the video's wipe. RACE_KAS_SYL=1 would cut a held word into syllable elements: gem | bi | ra)
    pcs = syllable_pieces(w) if os.environ.get("RACE_KAS_SYL", "0") == "1" else None
    if pcs and held_syllable(pcs):
        out = []
        for p, ps, pe in pcs:
            p = p.strip()
            if p:
                out.append((p, int(round(ps * 1000)), int(round(pe * 1000))))
        if len(out) >= 2:
            return out
    return [(txt, s, e)] if txt else []


def drop_faint_lines(L, work, max_share=0.25):
    """Leave out screen lines whose singing is only faint background voice (fade-outs, distant backing
    vocals): clearly quieter than the song's normal singing, or a bit quieter AND the words can't be
    made out. Returns (kept lines, removed lines)."""
    import wave
    import numpy as np
    vf = work / "vocals16k.wav"
    if not vf.exists() or len(L) < 6:
        return L, []
    with wave.open(str(vf)) as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
    def level(sig, rate, l):
        seg = sig[int(max(0, l["start"]) * rate):int(max(0, l["end"]) * rate)]
        return 20 * np.log10(np.sqrt(np.mean(seg ** 2)) + 1e-6) if len(seg) else -120.0

    db = [level(x, sr, l) for l in L]
    # compare the voice with the music at the same moment: in a fade-out both get quieter together
    # (the singer is still the lead, keep it); background voice is quiet while the music is not
    mf = work / "htdemucs" / "audio" / "no_vocals.wav"
    if mf.exists():
        try:
            import soundfile as sf
            m, msr = sf.read(str(mf), dtype="float32")
            if m.ndim > 1:
                m = m.mean(axis=1)
            m = m * 32768                                     # same scale as the 16-bit vocals
            db = [d - max(level(m, msr, l), 20.0) for d, l in zip(db, L)]
        except Exception:
            pass
    ref = float(np.median(db))
    rel = [d - ref for d in db]
    n = len(L)
    unclear = [r < -4 and l["score"] < 0.1 for r, l in zip(rel, L)]
    # clearly quiet lines go; a bit quiet + words not heard goes only at the start/end or next to
    # another such line (one odd line inside normal singing is more likely real singing)
    gone = {i for i in range(n) if rel[i] < -8 or
            (unclear[i] and (i == 0 or i == n - 1 or (i > 0 and unclear[i - 1]) or (i + 1 < n and unclear[i + 1])))}
    # then spread to quiet neighbours, so no half sentence is left next to a removed passage
    grew = True
    while grew:
        grew = False
        for i in range(n):
            if i not in gone and ((i - 1) in gone or (i + 1) in gone) and (rel[i] < -6 or unclear[i]):
                gone.add(i)
                grew = True
    # the song's last part (outro / fade-out) always stays, even when it is sung softly
    k = n - 1
    while k in gone:
        gone.discard(k)
        k -= 1
    faint = sorted(gone)
    if len(faint) > len(L) * max_share:               # never strip a big part of the song
        faint = sorted(sorted(faint, key=lambda i: rel[i])[:int(len(L) * max_share)])
        gone = set(faint)
    return [l for i, l in enumerate(L) if i not in gone], [dict(L[i], rel_db=rel[i]) for i in faint]


APOS = "'’‘`"
SEPARATORS = set(",，。.、!！?？;；:：…~～·")        # pauses: a space in Chinese / Japanese lines (上一代 下一代)


def clean_word(s):
    """Only the punctuation lyrics need on screen (as in the team's hand-made .kas files):
    apostrophes in words (don't, 'bout, thinkin'), hyphens joining words (anak-anak) and asterisks
    in censored words (f**k). Commas, full stops, ? ! " ( ) … and Chinese ，。！？、 etc. go."""
    def letter(c):
        return c.isalnum() or unicodedata.category(c)[0] == "M"
    out = []
    for i, c in enumerate(s):
        if letter(c) or c.isspace():
            out.append(c)
            continue
        prev_l = i > 0 and letter(s[i - 1])
        next_l = i + 1 < len(s) and letter(s[i + 1])
        if c in APOS and (prev_l or next_l):
            out.append(c)
        elif c in "-‐‑" and prev_l and next_l:
            out.append(c)
        elif c == "*" and (prev_l or next_l or (i > 0 and s[i - 1] == "*") or (i + 1 < len(s) and s[i + 1] == "*")):
            out.append(c)
        elif c in SEPARATORS and i > 0 and i + 1 < len(s) and is_cluster_char(s[i - 1]) and is_cluster_char(s[i + 1]):
            out.append(" ")
    return re.sub(r"\s+", " ", "".join(out))


def keep_mask(s):
    """For each character of a whole screen line: keep it, drop it, or turn it into a space.
    Decided with the whole line in view, so dicorong-corong, b-b-blah and ‘tuk keep their marks."""
    def letter(c):
        return c.isalnum() or unicodedata.category(c)[0] == "M"
    out = []
    for i, c in enumerate(s):
        prev_c = s[i - 1] if i > 0 else ""
        next_c = s[i + 1] if i + 1 < len(s) else ""
        prev_l, next_l = bool(prev_c) and letter(prev_c), bool(next_c) and letter(next_c)
        if letter(c) or c.isspace():
            out.append(c)
        elif c in APOS and (prev_l or next_l):
            out.append(c)
        elif c in "-‐‑" and prev_l and next_l:
            out.append(c)
        elif c == "*" and (prev_l or next_l or prev_c == "*" or next_c == "*"):
            out.append(c)
        elif c in SEPARATORS and prev_c and next_c and is_cluster_char(prev_c) and is_cluster_char(next_c):
            out.append(" ")
        elif c in SEPARATORS and next_c and not next_c.isspace() and prev_l:
            out.append(" ")                                  # "word,word" -> "word word"
        else:
            out.append("")
    return out


def strip_punct(L):
    """Remove the unneeded punctuation from every screen line, keeping each word's timing."""
    out = []
    for l in L:
        full = "".join(w["text"] for w in l["words"])
        mask = keep_mask(full)
        words, pos = [], 0
        for w in l["words"]:
            n = len(w["text"])
            t = re.sub(r"\s+", " ", "".join(mask[pos:pos + n]))
            pos += n
            if words and t.startswith(" ") and words[-1]["text"].endswith(" "):
                t = t.lstrip()
            if t.strip():
                lead = t[:len(t) - len(t.lstrip())]
                if lead and words and not words[-1]["text"].endswith(" "):
                    words[-1] = dict(words[-1], text=words[-1]["text"] + " ")
                words.append(dict(w, text=t.lstrip()))
            elif t and words and not words[-1]["text"].endswith(" "):
                words[-1] = dict(words[-1], text=words[-1]["text"] + " ")
        if words:
            words[-1] = dict(words[-1], text=words[-1]["text"].rstrip())
            out.append(dict(l, words=words, text="".join(w["text"] for w in words)))
    return out


# CLD Knowledge Handbook 8.4 — Subtitle Font & Position Settings / Subtitle Colour Settings
def trad_font():
    """(family name, font file) for Traditional-character songs (粤语 / 闽南语 / 日语, the team's rule Dec 2026):
    方正细圆繁体 when this PC has it, else Windows' Microsoft JhengHei (微软正黑体)."""
    try:
        import winreg
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                key = winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts")
            except OSError:
                continue
            i = 0
            while True:
                try:
                    name, val, _ = winreg.EnumValue(key, i)
                except OSError:
                    break
                i += 1
                if re.search(r"XiYuan-M01T|细圆繁|細圓繁", name + " " + str(val)):
                    p = Path(val) if Path(val).is_absolute() else Path("C:/Windows/Fonts") / val
                    if p.exists():
                        return "方正细圆繁体", p
    except ImportError:
        pass
    p = Path("C:/Windows/Fonts/msjh.ttc")
    return "Microsoft JhengHei", (p if p.exists() else None)


TRAD_FONT = trad_font()[0] if os.name == "nt" else "Microsoft JhengHei"
KAS_STYLE = {
    # Chinese / Korean / Thai / Tamil, as in the team's finished (PINYIN) .kas files (DREAMER, VOICELESS,
    # KALAI, 新年好YOUNG): 方正细圆简体, size 100, top X100 Y820, bottom X-100 Y1000
    "asian": {"font": "方正细圆简体", "size": 100, "row1": (100, 820), "row2": (-100, 1000)},
    # 粤语 / 闽南语: the same places, in a Traditional (繁体) font (the team's rule, Dec 2026)
    "asian_trad": {"font": TRAD_FONT, "size": 100, "row1": (100, 820), "row2": (-100, 1000)},
    # Japanese, places as in the team's BoA file (top X100 Y800, bottom X-100 Y980); font Traditional (繁体)
    # since Dec 2026 (was Calibri, which SAYATOO drew with Microsoft YaHei)
    "asian_ja": {"font": TRAD_FONT, "size": 100, "row1": (100, 800), "row2": (-100, 980)},
    # Malay / English (and other Latin-script songs): Calibri, size 100, top X100 Y840, bottom X-100 Y970
    "latin": {"font": "Calibri", "size": 100, "row1": (100, 840), "row2": (-100, 970)},
}
KAS_VOICE_RGB = {"male": (22, 45, 137), "female": (255, 0, 0), "duet": (20, 137, 25)}   # blue / red / green
ASIAN_LANG_WORDS = ("华语", "中文", "国语", "粤语", "福建", "闽南", "客家", "潮州", "日语", "韩语", "泰语", "淡米尔",
                    "chinese", "mandarin", "cantonese", "hokkien", "japanese", "korean", "thai", "tamil")
HANGUL_RE = re.compile(r"[가-힯ᄀ-ᇿ]")
THAI_RE = re.compile(r"[฀-๿]")
TAMIL_RE = re.compile(r"[஀-௿]")


TRAD_LANG_RE = re.compile(r"粤|粵|广东|廣東|cantonese|闽南|閩南|福建|台语|台語|hokkien|taiwanese", re.I)
SIMP_LANG_RE = re.compile(r"华语|華語|国语|國語|中文|普通话|mandarin", re.I)


def chinese_script(lines, name):
    """The team's rule: Mandarin (华语) lyrics in Simplified characters, Cantonese (粤语) and Hokkien
    (闽南语 / 福建) lyrics in Traditional characters — whichever way they were pasted. Language from the
    "Singer - Song - Language" name. Returns (lines, what was done or None)."""
    if not any(HAN_RE.search(l) for l in lines) or any(KANA_RE.search(l) for l in lines):
        return lines, None                                 # no Chinese (or Japanese: leave its kanji alone)
    n = name or ""
    if TRAD_LANG_RE.search(n):
        cfg = "s2hk" if re.search(r"粤|粵|广东|廣東|cantonese", n, re.I) else "s2tw"
        what = "Traditional (繁体)"
    elif SIMP_LANG_RE.search(n):
        cfg, what = "t2s", "Simplified (简体)"
    else:
        return lines, None
    try:
        from opencc import OpenCC
        cc = OpenCC(cfg)
    except Exception as ex:
        print(f"  (could not convert to {what}: {ex})")
        return lines, None
    out = [cc.convert(l) for l in lines]
    changed = sum(a_ != b_ for a_, b_ in zip(lines, out))
    return out, (f"{what}: {changed} row(s) converted" if changed else None)


LATIN_LANG_RE = re.compile(r"英语|英語|马来语|馬來語|印尼语|西班牙语|法语|德语|菲律宾语|english|malay|indonesian|"
                           r"spanish|french|german|filipino|tagalog", re.I)


CANTO_LANG_RE = re.compile(r"粤|粵|广东|廣東|cantonese", re.I)
_YUE_INIT = ("gw", "kw", "ng", "b", "p", "m", "f", "d", "t", "n", "l", "g", "k", "h", "w", "z", "c", "s", "j")
_yue_ok = None


def jyutping_to_yale(jp):
    """One Jyutping syllable (jau5) as hongkongvision.com's Yale spelling (yau5): j -> y, z -> j, c -> ch,
    eo / oe -> eu, a lone aa -> a (下 ha), jyu -> yu (於 yu, 月 yut). Tone numbers only with RACE_YUE_TONES=1."""
    m = re.fullmatch(r"([a-z]+?)([1-6]?)", (jp or "").strip().lower())
    if not m:
        return jp
    body, tone = m.groups()
    ini = next((i for i in _YUE_INIT if body.startswith(i) and len(body) > len(i)), "")
    fin = body[len(ini):]
    if body in ("m", "ng"):
        ini, fin = "", body
    if ini == "j" and fin.startswith("yu"):
        ini = ""
    ini = {"j": "y", "z": "j", "c": "ch"}.get(ini, ini)
    fin = fin.replace("oe", "eu").replace("eo", "eu")
    if fin == "aa":
        fin = "a"
    return ini + fin + (tone if os.environ.get("RACE_YUE_TONES") == "1" else "")


def line_cantonese(text):
    """Cantonese readings (Yale) for every Han character in a line, read with the words around it (行 hang /
    hong). Mandarin pinyin when the Cantonese dictionary (ToJyutping) is missing."""
    global _yue_ok
    hans = [c for c in text if HAN_CHAR.match(c)]
    if not hans:
        return []
    try:
        import ToJyutping
        jl = ToJyutping.get_jyutping_list("".join(hans))
        _yue_ok = True
    except Exception as e:
        if _yue_ok is None:
            print(f"  (no Cantonese dictionary — {e}; Mandarin pinyin instead. Install: pip install ToJyutping)")
        _yue_ok = False
        return line_pinyin(text)
    out = []
    for c, jp in jl:
        if not HAN_CHAR.match(c):
            continue
        jp = (jp or "").split()[0] if jp else ""
        out.append(jyutping_to_yale(jp) if jp else "")
    return (out + [""] * len(hans))[:len(hans)]


def kas_language(name, L):
    """Font group — 'asian' (华语 etc., 简体 font), 'asian_trad' (粤语 / 闽南语, 繁体 font), 'asian_ja'
    (日语, 繁体 font) or 'latin' — and which pronunciation to add: zh / ja / ko / th / None."""
    text = " ".join(l["text"] for l in L)
    low = name.lower()
    script = ("ja" if KANA_RE.search(text) else "ko" if HANGUL_RE.search(text) else "th" if THAI_RE.search(text)
              else "zh" if HAN_RE.search(text) else "ta" if TAMIL_RE.search(text) else None)
    asian = bool(script) or any(w in low for w in ASIAN_LANG_WORDS)
    group = "asian" if asian else "latin"
    lang = ([p.strip() for p in re.split(r"\s+[-–]\s+", name or "")] or [""])[-1]
    # named 英语 / 马来语 ...: a Latin-script song, also with a few Chinese / Japanese characters in its lyrics
    # (YELLOWCARD 乐队, MICHAEL JACKSON 迈克尔: they made it 方正细圆 with letter spacing)
    letters = [c for c in text if c.isalpha()]
    # ... but a song sung partly in Japanese / Korean / Thai is not (PSYCHIC FEVER - WHAT'S HAPPENIN, named 英语:
    # 39 of 75 lines Japanese, only 21 % of the letters as kanji are dense) — those lines get their romaji
    rx_ = {"ja": KANA_RE, "ko": HANGUL_RE, "th": THAI_RE}.get(script)
    sung = rx_ is not None and (lambda n: n >= 3 and n >= 0.15 * len(L))(sum(bool(rx_.search(l["text"])) for l in L))
    if LATIN_LANG_RE.search(lang) and not sung and sum(ord(c) > 0x2FF for c in letters) < 0.3 * max(1, len(letters)):
        return "latin", None
    if script == "ja" or re.search(r"日语|日語|japanese", lang, re.I):
        group = "asian_ja"
    elif asian and script in ("zh", None) and TRAD_LANG_RE.search(lang or name):
        group = "asian_trad"
        # 粤语 songs get Cantonese readings (Yale, as hongkongvision.com writes them), not Mandarin pinyin
        if script == "zh" and CANTO_LANG_RE.search(lang or name):
            script = "yue"
    # Tamil gets its romanization too (Studio, Dec 2026; it used to have none)
    return group, script


def abgr(rgb):
    r, g, b = rgb
    return (255 << 24) | (b << 16) | (g << 8) | r


_kakasi = None

# Korean Revised Romanization, one syllable at a time (as in the team's files: 속 sok, 못 mot, 걸 geol)
_KO_INIT = ["g", "kk", "n", "d", "tt", "r", "m", "b", "pp", "s", "ss", "", "j", "jj", "ch", "k", "t", "p", "h"]
_KO_VOW = ["a", "ae", "ya", "yae", "eo", "e", "yeo", "ye", "o", "wa", "wae", "oe", "yo", "u", "wo", "we", "wi",
           "yu", "eu", "ui", "i"]
_KO_FIN = ["", "k", "k", "k", "n", "n", "n", "t", "l", "k", "m", "l", "l", "l", "p", "l", "m", "p", "p", "t", "t",
           "ng", "t", "t", "k", "t", "p", "t"]


def korean_rr(ch):
    o = ord(ch) - 0xAC00
    if not 0 <= o < 11172:
        return None
    return _KO_INIT[o // 588] + _KO_VOW[(o % 588) // 28] + _KO_FIN[o % 28]


_TH_SONORANT = set("งญนมยรลว")
_TH_LEAD = set("เแโใไ")
_th_cache = {}


class _ThSyl(str):
    """A Thai syllable with what the syllables before it tell about its sound: .hi = a high-class letter
    leads it (ส|วัส = sà-wàt), .rep = the syllable ๆ repeats."""
    hi = False
    rep = None


_TH_CLUSTER = {"กร", "กล", "กว", "ขร", "ขล", "ขว", "คร", "คล", "คว", "ปร", "ปล", "พร", "พล", "ผล", "ตร", "บร",
               "บล", "ฟร", "ฟล", "ดร"}
_TH_TRUE_CL = {"ทร": "s", "สร": "s", "ศร": "s", "ซร": "s", "จร": "j"}     # ทราย = saai
_TH_ABOVE = set("ัิีึืุู็ำ")   # ั ิ ี ึ ื ุ ู ็ ำ
_TH_TONE = set("่้๊๋")                                 # ่ ้ ๊ ๋
_TH_VOWEL_ANY = _TH_ABOVE | set("าะเแโใไๅ")


def _th_cons(c):
    return "ก" <= c <= "ฮ"


_th_dict = []


def _th_fix_syllables(word, parts):
    """Repairs to the dictionary syllables of one Thai word: คร|อง = ครอง, ส|วัส (สวัส), น|ภา (นภา)."""
    out = []
    for p in parts:
        if out and p[:1] == "อ" and len(p) >= 2 and _th_cons(p[1]) and len(out[-1]) == 2 and \
                all(_th_cons(c) for c in out[-1]) and out[-1] in _TH_CLUSTER:
            out[-1] = out[-1] + p                      # คร|อง: one syllable ครอง (krong)
            continue
        out.append(p)
    # จา|กลา: the cluster's first letter ends the syllable before (จาก|ลา) when both are words
    try:
        from pythainlp.corpus import thai_words as _tw
        words = _th_dict[0] if _th_dict else _th_dict.append(set(_tw())) or _th_dict[0]
    except Exception:
        words = set()
    for k in range(len(out) - 1):
        a, b = out[k], out[k + 1]
        if len(b) >= 3 and b[:2] in _TH_CLUSTER and a and not _th_cons(a[-1]) and \
                (a + b[0]) in words and b[1:] in words:
            out[k], out[k + 1] = a + b[0], b[1:]
    res = []
    for p in out:
        # a first letter with no vowel of its own before a letter that has one: its own syllable
        # (สวัส = ส|วัส sà-wàt, นภา = น|ภา, ปฏิ = ป|ฏิ), not a cluster or a leading ห / อ
        if len(p) >= 3 and _th_cons(p[0]) and _th_cons(p[1]) and p[:2] not in _TH_CLUSTER and \
                p[:2] not in _TH_TRUE_CL and p[0] not in "หอ" and (p[2] in _TH_ABOVE or p[2] in "าะ") and \
                not any(c in _TH_TONE for c in p[:1]):
            a, b = _ThSyl(p[0]), _ThSyl(p[1:])
            b.hi = p[0] in _TH_HIGH and p[1] in _TH_SONORANT
            res += [a, b]
            continue
        res.append(_ThSyl(p))
    return res


def thai_syllables(text):
    """Thai text cut into syllables (ยิ่ง|วัน|เว|ลา|ผ่าน|ไป); the pieces join back to the same text.
    Cut into dictionary words first, then each word into syllables (เท|ลง, not เทลง)."""
    try:
        from pythainlp.tokenize import syllable_tokenize
        allp = []
        for w in thai_words(text):
            if not THAI_RE.search(w):
                allp.append(w)
                continue
            parts = [p for p in syllable_tokenize(w, keep_whitespace=True) if p]
            if "".join(parts) != w:
                parts = [w]
            allp += parts
        out = _th_fix_syllables(text, allp)
        if "".join(out) == text:
            for k, s in enumerate(out):
                if s.strip() == "ๆ":
                    j = k - 1
                    while j >= 0 and not out[j].strip():
                        j -= 1
                    if j >= 0:
                        out[k].rep = out[j]
            return out
    except Exception:
        pass
    return [_ThSyl(text[a:b]) for a, b in token_spans(text)] or [_ThSyl(text)]   # fallback: letter clusters


# Thai -> the thai2english.com spelling (sà-wàt-dee kráp, hák jâo lăai), built here from Thai spelling
# rules: the site itself cannot be read by a program. Tone marks: à low, â falling, á high, ă rising.
_TH_HIGH = set("ขฃฉฐถผฝศษสห")
_TH_MID = set("กจฎฏดตบปอ")
_TH_INIT = {"ก": "g", "ข": "k", "ฃ": "k", "ค": "k", "ฅ": "k", "ฆ": "k", "ง": "ng", "จ": "j", "ฉ": "ch",
            "ช": "ch", "ซ": "s", "ฌ": "ch", "ญ": "y", "ฎ": "d", "ฏ": "dt", "ฐ": "t", "ฑ": "t", "ฒ": "t",
            "ณ": "n", "ด": "d", "ต": "dt", "ถ": "t", "ท": "t", "ธ": "t", "น": "n", "บ": "b", "ป": "bp",
            "ผ": "p", "ฝ": "f", "พ": "p", "ฟ": "f", "ภ": "p", "ม": "m", "ย": "y", "ร": "r", "ล": "l",
            "ว": "w", "ศ": "s", "ษ": "s", "ส": "s", "ห": "h", "ฬ": "l", "อ": "", "ฮ": "h"}
_TH_FINAL = {**{c: "k" for c in "กขคฆ"}, **{c: "t" for c in "จชซฌฎฏฐฑฒดตถทธศษส"},
             **{c: "p" for c in "บปพฟภ"}, **{c: "n" for c in "ญณนรลฬ"}, "ม": "m", "ง": "ng",
             "ว": "w", "ย": "y"}
_TH_LONG = {"aa", "ee", "oo", "ay", "ae:", "oh", "or", "er", "iia", "euua", "uua", "eu:", "o:"}
_TH_MARK = {"low": "̀", "falling": "̂", "high": "́", "rising": "̆"}
# words the spelling rules get wrong (short vowels written long, and the like)
_TH_WORDS = {"ก็": "gôr", "ก้": "gôr", "ท่าน": "tân", "เต้น": "dtên", "เล่น": "lên", "เช่น": "chên",
             "เพราะ": "prór", "น้ำ": "nám", "เก่ง": "gèng", "เป็น": "bpen", "เห็น": "hĕn", "เด็ก": "dèk",
             "ไหม": "măi", "ไง": "ngai", "นะ": "ná", "จ้ะ": "jâ", "จ๊ะ": "já", "ค่ะ": "kâ", "คะ": "ká",
             "ครับ": "kráp", "ได้": "dâai", "เล่ม": "lêm", "เป็ด": "bpèt", "หรอก": "ròk", "หนอ": "nŏr", "ฉัน": "chăn", "เขา": "kăo", "ใคร": "krai",
             "ทำไม": "tam-mai", "อย่างไร": "yàang-rai", "ทราบ": "sâap"}


def _th_tone_mark(rom, tone):
    if tone == "mid" or not rom:
        return rom
    m = re.search(r"[aeiou]", rom)
    if not m:
        return rom
    import unicodedata
    i = m.start()
    return unicodedata.normalize("NFC", rom[:i + 1] + _TH_MARK[tone] + rom[i + 1:])


def thai_rom_t2e(syl, hi=False):
    """One Thai syllable in the thai2english.com spelling (hák, jâo, lăai, gluua, mĕuuan, dtòr)."""
    s = syl.strip()
    if not s or not THAI_RE.search(s):
        return None
    if s in _TH_WORDS:
        return _TH_WORDS[s]
    # silent letters: the letter under ์ (and its vowel: รันดิ์ = รัน, หารย์ = หาร, วาห์ = วา)
    while "์" in s:
        i = s.index("์")
        j = i - 1
        if j >= 0 and s[j] in _TH_ABOVE:
            j -= 1
        s = s[:max(j, 0)] + s[i + 1:]
    s = s.replace("ๆ", "").replace("ฯ", "")
    tone_m = next((c for c in s if c in _TH_TONE), None)
    s = "".join(c for c in s if c not in _TH_TONE)
    if not s:
        return None
    lv = s[0] if s[0] in "เแโใไ" else ""
    r = s[1:] if lv else s
    if not r or not _th_cons(r[0]):
        return None
    c1 = r[0]
    cls = "H" if c1 in _TH_HIGH else "M" if c1 in _TH_MID else "L"
    init, k = _TH_INIT.get(c1, ""), 1
    nxt = r[1] if len(r) > 1 else ""
    if c1 == "ห" and nxt in _TH_SONORANT and (len(r) > 2 or lv) and \
            not (nxt == "ว" and not lv and len(r) == 3 and _th_cons(r[2])):    # ห้วง = hûuang
        cls, init, k = "H", _TH_INIT[nxt], 2                       # หลาย, เหมือน, ไหร่: ห sets the tone
    elif c1 == "อ" and nxt == "ย":
        cls, init, k = "M", "y", 2                                 # อยู่, อย่า
    elif r[:2] in _TH_TRUE_CL and len(r) > 2:
        init, k = _TH_TRUE_CL[r[:2]], 2
        cls = "H" if c1 in _TH_HIGH else "M" if c1 in _TH_MID else "L"
    elif r[:2] in _TH_CLUSTER and (lv or (len(r) > 2 and (r[2] in _TH_VOWEL_ANY or r[2] in "อว" or
                                                          (len(r) == 3 and _th_cons(r[2]))))):
        init, k = _TH_INIT[c1] + _TH_INIT[nxt], 2                  # กลัว gluua, ครอง krong, ความ kwaam
    if hi and cls == "L" and k == 1:
        cls = "H"
    rest = r[k:]
    vowel, fin = None, ""

    def finals(x):
        x = "".join(c for c in x if _th_cons(c))
        return _TH_FINAL.get(x[0], "") if x else ""
    if lv in ("ใ", "ไ"):
        vowel, fin = "ai", ""
    elif lv == "โ":
        vowel = "o" if rest.startswith("ะ") else "oh"
        fin = finals(rest.lstrip("ะ"))
    elif lv == "แ":
        vowel = "ae" if ("ะ" in rest or "็" in rest) else "ae:"
        fin = finals(rest.replace("ะ", "").replace("็", ""))
    elif lv == "เ":
        if rest.startswith("าะ"):
            vowel, fin = "o", finals(rest[2:])
        elif rest.startswith("า"):
            vowel, fin = "ao", ""
        elif rest.startswith("ีย"):
            vowel, fin = "iia", finals(rest[2:])
        elif rest.startswith("ือ"):
            vowel, fin = "euua", finals(rest[2:])
        elif rest.startswith("ิ"):
            vowel, fin = "er", finals(rest[1:])
        elif rest.startswith("อ"):
            vowel, fin = "er", finals(rest[1:])
        elif rest.startswith("ย"):
            vowel, fin = "oiie", ""
        elif "็" in rest or rest.startswith("ะ"):
            vowel, fin = "e", finals(rest.replace("็", "").replace("ะ", ""))
        else:
            vowel, fin = "ay", finals(rest)
    else:
        v0 = rest[:1]
        if v0 == "ั":                                         # ั
            if rest[1:2] == "ว":
                vowel, fin = "uua", finals(rest[2:])
            else:
                vowel, fin = "a", finals(rest[1:])
        elif v0 == "า":
            vowel, fin = "aa", finals(rest[1:])
        elif v0 == "ำ":
            vowel, fin = "am", ""
        elif v0 == "ิ":
            vowel, fin = "i", finals(rest[1:])
        elif v0 == "ี":
            vowel, fin = "ee", finals(rest[1:])
        elif v0 == "ึ":
            vowel, fin = "eu", finals(rest[1:])
        elif v0 == "ื":
            vowel, fin = "eu:", finals(rest[1:].lstrip("อ"))
        elif v0 == "ุ":
            vowel, fin = "u", finals(rest[1:])
        elif v0 == "ู":
            vowel, fin = "oo", finals(rest[1:])
        elif v0 == "ะ":
            vowel, fin = "a", ""
        elif v0 == "อ":
            vowel, fin = ("or", "") if len(rest) == 1 else ("o:", finals(rest[1:]))
        elif v0 == "ว" and len(rest) >= 2:
            vowel, fin = "uua", finals(rest[1:])
        elif v0 == "ร" and len(rest) == 2 and rest[1] == "ร":
            vowel, fin = "an", ""
        elif v0 == "็":
            vowel, fin = "e", finals(rest[1:])
        elif not rest:
            vowel, fin = "a", ""                                   # a letter alone: sà, ná
        else:
            vowel, fin = "o", finals(rest)                         # ฝน fŏn, จง jong, ดร don
    if vowel is None:
        return None
    long_ = vowel in _TH_LONG
    v = vowel.rstrip(":")
    # the final sound joined to the vowel
    if fin == "y":
        v = {"aa": "aai", "o": "oi", "u": "ui", "uua": "uuay", "euua": "euuay", "oh": "ohy", "er": "oiie"}.get(v, v + "i")
        fin = ""
    elif fin == "w":
        v = {"aa": "aao", "i": "iu", "iia": "ieow", "ay": "eo", "ae": "aeo", "a": "ao", "e": "eo"}.get(v, v + "o")
        fin = ""
    rom = init + v + fin
    dead = fin in ("k", "t", "p") or (not fin and not long_ and v in ("a", "i", "eu", "u", "e", "o", "ae"))
    if tone_m == "่":
        tone = "falling" if cls == "L" else "low"
    elif tone_m == "้":
        tone = "high" if cls == "L" else "falling"
    elif tone_m == "๊":
        tone = "high"
    elif tone_m == "๋":
        tone = "rising"
    elif dead:
        tone = ("high" if not long_ else "falling") if cls == "L" else "low"
    else:
        tone = "rising" if cls == "H" else "mid"
    return _th_tone_mark(rom, tone)


def thai_words(text):
    """Thai text cut into words (dictionary-based), joining back to the same text."""
    try:
        from pythainlp.tokenize import word_tokenize
        parts = [p for p in word_tokenize(text, keep_whitespace=True) if p]
        if "".join(parts) == text:
            return parts
    except Exception:
        pass
    return text.split(" ")


def thai_rom(syl):
    """One Thai syllable as the team writes it now: the thai2english.com spelling (Studio, Dec 2026).
    RACE_THAI_ROM=easy = the earlier spelling."""
    if getattr(syl, "rep", None) is not None:
        return thai_rom(syl.rep)                           # ทุกๆ = túk túk
    if os.environ.get("RACE_THAI_ROM", "t2e") == "easy":
        return thai_rom_easy(syl)
    try:
        r = thai_rom_t2e(syl, getattr(syl, "hi", False))
    except Exception:
        return thai_rom_easy(syl)
    if r and os.environ.get("RACE_THAI_TONES", "0") != "1":
        # the team writes the site's spelling without its tone marks (JEFF SATUR - เหมือนวิวาห์: fon,
        # duuang, koiie); RACE_THAI_TONES=1 keeps them (fŏn)
        import unicodedata
        r = unicodedata.normalize("NFC", "".join(c for c in unicodedata.normalize("NFD", r)
                                                 if not unicodedata.combining(c)))
    return r


def thai_rom_easy(syl):
    """One Thai syllable in the easy-reading romanization of the team's Thai videos
    (GAWIN - GONE AWAY: ying wan way-laa paan bpai tao rai / rak kong ter tee mee mai)."""
    syl = syl.strip()
    if not syl or not THAI_RE.search(syl):
        return None
    if syl in _th_cache:
        return _th_cache[syl]
    try:
        from pythainlp.transliterate import romanize
    except Exception:
        from unidecode import unidecode
        return unidecode(syl).strip() or None
    k = 0
    while k < len(syl) and syl[k] in _TH_LEAD:
        k += 1
    s2 = syl
    if k < len(syl) - 1 and syl[k] == "ห" and syl[k + 1] in _TH_SONORANT:
        s2 = syl[:k] + syl[k + 1:]                     # silent ห (tone only): เหมือน = muean, not emuen
        k_init = syl[k + 1]
    else:
        k_init = syl[k] if k < len(syl) else ""
    try:
        r = romanize(s2, engine="royin").strip().lower()
    except Exception:
        r = ""
    if syl in ("ก็", "ก้"):
        _th_cache[syl] = "gor"
        return "gor"
    if k_init == "ห" and r and not r.startswith("h"):
        r = "h" + r                                    # ห่าง = haang (the romanizer drops this h)
    r = re.sub(r"[^a-z\-]", "", r)                     # no leftover Thai marks (ก็ -> g็)
    if not r:
        return None
    # initial sound, the way the team writes it: ป bp, ต dt, ก g, จ j, aspirated th/ph/kh -> t/p/k
    if k_init == "ป" and r.startswith("p"):
        r = "bp" + r[1:]
    elif k_init in "ตฏ" and r.startswith("t") and not r.startswith("th"):
        r = "dt" + r[1:]
    elif k_init == "ก" and r.startswith("k") and not r.startswith("kh"):
        r = "g" + r[1:]
    elif k_init == "จ" and r.startswith("ch"):
        r = "j" + r[2:]
    elif r[:2] in ("th", "ph", "kh"):
        r = r[0] + r[2:]
    body = syl[k:]
    # vowels: long ones written double, เ-อ er, -ือ eu
    r = r.replace("oe", "er").replace("uea", "eua").replace("ue", "eu")
    if "า" in body and "ำ" not in body and not syl.startswith("เ"):
        r = re.sub(r"a(?!a)", "aa", r, count=1)
    if "ี" in body:
        r = r.replace("i", "ee", 1)
    if "ู" in body:
        r = r.replace("u", "oo", 1)
    if syl.startswith("เ") and r.endswith("e") and len(body) <= 2:
        r = r[:-1] + "ay"                             # เว = way
    _th_cache[syl] = r
    return r


_SMALL_KANA = set("ゃゅょぁぃぅぇぉャュョァィゥェォゎヮ")


def japanese_readings(chars):
    """Romaji for each character of a run of Japanese text, read as a whole phrase (集め -> atsu|me,
    明日 -> a|su), the way the team splits readings over the characters."""
    global _kakasi
    if _kakasi is None:
        import pykakasi
        _kakasi = pykakasi.kakasi()
    k = _kakasi

    def roma(kana):
        return "".join(p["hepburn"] for p in k.convert(kana)) if kana else ""

    def morae(kana):
        out = []
        for c in kana:
            if out and (c in _SMALL_KANA or c == "ー"):        # long vowel joins the sound before it
                out[-1] += c
            else:
                out.append(c)
        return out

    res = []
    for item in k.convert("".join(chars)):
        orig, hira = item["orig"], item["hira"]
        if not any(HAN_RE.match(c) for c in orig):
            for m_ in morae(orig):                         # kana: every character its own sound
                res.append(roma(m_))
                res += [""] * (len(m_) - 1)
            continue
        # kanji with kana around it: the kana keep their own sound, the kanji share the rest
        pre = len(orig) - len(orig.lstrip("ぁ-ゖァ-ヺー"))
        pre = 0
        while pre < len(orig) and not HAN_RE.match(orig[pre]):
            pre += 1
        suf = 0
        while suf < len(orig) - pre and not HAN_RE.match(orig[len(orig) - 1 - suf]):
            suf += 1
        core = orig[pre:len(orig) - suf]
        kana_pre, kana_suf = orig[:pre], orig[len(orig) - suf:]
        reading = hira
        if kana_pre and reading.startswith(kana_pre):
            reading = reading[len(kana_pre):]
        if kana_suf and reading.endswith(kana_suf):
            reading = reading[:len(reading) - len(kana_suf)]
        res += [roma(c) for c in kana_pre]
        ms = morae(reading)
        n = len(core)
        share = [len(ms) // n + (1 if i < len(ms) % n else 0) for i in range(n)]
        p = 0
        for s_ in share:
            res.append(roma("".join(ms[p:p + s_])))
            p += s_
        res += [roma(c) for c in kana_suf]
    return (res + [""] * len(chars))[:len(chars)]


def phonetic_for_chars(chars, kind):
    """Reading for every character of a screen line (None where nothing goes above): pinyin for Chinese
    (read with the whole line, so 长 / 了 get the right sound), romaji for Japanese (read phrase by
    phrase), Revised Romanization for Korean, romanization for Thai. Same in the .kas and the video."""
    out = [None] * len(chars)
    if not kind:
        return out
    if kind == "ta":
        # Tamil: one romanization per word, on the word's first letter ("" = the rest of that word)
        i = 0
        while i < len(chars):
            if not TAMIL_RE.match(chars[i]):
                i += 1
                continue
            j = i
            while j < len(chars) and TAMIL_RE.match(chars[j]):
                j += 1
            rd = tamil_rom("".join(chars[i:j]))
            out[i:j] = [rd or None] + [""] * (j - i - 1)
            i = j
        return out
    i = 0
    while i < len(chars):
        if not is_cluster_char(chars[i]):
            i += 1
            continue
        j = i
        while j < len(chars) and is_cluster_char(chars[j]):
            j += 1
        run = chars[i:j]
        if kind == "th":
            # one reading per syllable, on the syllable's first letter ("" = the rest of that syllable)
            o = i
            for syl in thai_syllables("".join(run)):
                rd = thai_rom(syl)
                out[o:o + len(syl)] = [rd or None] + [""] * (len(syl) - 1)
                o += len(syl)
        elif kind == "ja":
            out[i:j] = [r or None for r in japanese_readings(run)]
        elif kind in ("zh", "yue"):
            hans = [k for k, c in enumerate(run) if HAN_CHAR.match(c)]
            pys = (line_cantonese if kind == "yue" else line_pinyin)("".join(run[k] for k in hans))
            for k, p in zip(hans, pys):
                out[i + k] = p or None
        else:
            out[i:j] = [kas_phonetic(c, kind) for c in run]
        i = j
    return out


# Tamil -> the romanization singers read on Tamil lyric sites ("naan unnai kaadhalikkiraen"): long vowels
# doubled, ழ = zh, and the stops sounded as they are sung (க k / g, ச s / ch / j, ட t / d, த th / dh, ப p / b,
# ற்ற tr, ன்ற ndr). Studio, Dec 2026.
_TA_VOWEL = {"அ": "a", "ஆ": "aa", "இ": "i", "ஈ": "ee", "உ": "u", "ஊ": "oo", "எ": "e", "ஏ": "ae", "ஐ": "ai",
             "ஒ": "o", "ஓ": "o", "ஔ": "au"}
_TA_SIGN = {"ா": "aa", "ி": "i", "ீ": "ee", "ு": "u", "ூ": "oo", "ெ": "e", "ே": "ae", "ை": "ai", "ொ": "o",
            "ோ": "o", "ௌ": "au", "ௗ": "au"}
_TA_CONS = {"க": "k", "ங": "ng", "ச": "s", "ஜ": "j", "ஞ": "nj", "ட": "t", "ண": "n", "த": "th", "ந": "n",
            "ன": "n", "ப": "p", "ம": "m", "ய": "y", "ர": "r", "ற": "r", "ல": "l", "ள": "l", "ழ": "zh", "வ": "v",
            "ஶ": "sh", "ஷ": "sh", "ஸ": "s", "ஹ": "h"}


def tamil_rom(word):
    """One Tamil word in Latin letters, as it is sung: நான் naan, உன்னை unnai, காதலிக்கிறேன் kaadhalikkiraen,
    பஞ்சம் panjam, தங்கம் thangam, சொல்லு sollu, கற்று katru, என்று endru."""
    # syllables: (consonant or None, vowel text; "" = a dead consonant with ்), or a plain character
    syl, i, w = [], 0, word
    while i < len(w):
        c = w[i]
        if c in _TA_CONS:
            nxt = w[i + 1] if i + 1 < len(w) else ""
            if nxt == "்":
                syl.append((c, ""))
                i += 2
            elif nxt in _TA_SIGN:
                syl.append((c, _TA_SIGN[nxt]))
                i += 2
            else:
                syl.append((c, "a"))
                i += 1
        elif c in _TA_VOWEL:
            syl.append((None, _TA_VOWEL[c]))
            i += 1
        elif c == "ஃ":
            syl.append((None, "h"))
            i += 1
        else:
            syl.append((None, c.lower()))                       # Latin letters, digits, marks: as they are
            i += 1
    out = []
    for k, (c, v) in enumerate(syl):
        if c is None:
            out.append(v)
            continue
        prev = syl[k - 1] if k else None
        first = prev is None
        dead_prev = prev[0] if prev and prev[0] and prev[1] == "" else None    # the consonant before, with ்
        voiced_after = prev is not None and (prev[1] != "" or prev[0] is None)  # between vowels
        s = _TA_CONS[c]
        after_nasal = dead_prev in ("ங", "ஞ", "ண", "ந", "ம", "ன")          # அன்பே anbae, தங்கம் thangam
        if after_nasal and c in ("க", "ச", "ட", "த", "ப"):
            out_s = {"க": "g", "ச": "j", "ட": "d", "த": "dh", "ப": "b"}[c]
            out.append(out_s + v if v else out_s)
            continue
        if c == "க":
            s = "g" if dead_prev == "ங" or (voiced_after and not first) else "k"
        elif c == "ச":
            s = "j" if dead_prev == "ஞ" else ("ch" if dead_prev in ("ச", "ட", "ற", "த") else "s")
        elif c == "ட":
            s = "d" if dead_prev == "ண" or (voiced_after and not first) else "t"
        elif c == "த":
            s = "dh" if dead_prev == "ந" or (voiced_after and not first) else "th"
            if dead_prev == "த":
                s = "th"
        elif c == "ப":
            s = "b" if dead_prev == "ம" or (voiced_after and not first) else "p"
        elif c == "ற":
            if dead_prev == "ற":
                s = "r"                                         # ற்ற: "tr" (the dead ற gave the t)
            elif dead_prev == "ன":
                s = "dr"                                        # ன்ற: "ndr"
        elif c == "ஞ":
            s = "gn" if first else ("n" if v == "" else "nj")
        if v == "":                                             # a dead consonant
            nxt = syl[k + 1][0] if k + 1 < len(syl) else None
            if c == "ற" and nxt == "ற":
                s = "t"
            elif c in ("ங", "ஞ") and nxt in ("க", "ச"):
                s = "n"
            elif c == "த" and nxt == "த":
                s = "th"                                        # முத்தம் muththam, as lyric sites write it
            elif c in ("க", "ட", "ப") and nxt == c:
                s = {"க": "k", "ட": "t", "ப": "p"}[c]
            elif c == "ச" and nxt == "ச":
                s = "c"
            out.append(s)
        else:
            out.append(s + v)
    return "".join(out)


def kas_phonetic(txt, kind):
    """Pinyin (Chinese) or romanization (Japanese / Korean / Thai) for one .kas element."""
    global _kakasi
    try:
        if kind in ("zh", "yue"):
            py = (line_cantonese if kind == "yue" else line_pinyin)(txt) if HAN_CHAR.match(txt) else []
            return py[0] if py else None
        if kind == "ja":
            if not (KANA_RE.search(txt) or HAN_RE.search(txt)):
                return None
            if _kakasi is None:
                import pykakasi
                _kakasi = pykakasi.kakasi()
            return "".join(p["hepburn"] for p in _kakasi.convert(txt)) or None
        if kind == "ko":
            parts = [korean_rr(c) for c in txt if HANGUL_RE.match(c)]
            return " ".join(p for p in parts if p) or None
        if kind == "th":
            if not THAI_RE.search(txt):
                return None
            parts = [thai_rom(s) for s in thai_syllables(txt)]
            return " ".join(p for p in parts if p) or None
        if kind == "ta":
            if not TAMIL_RE.search(txt):
                return None
            return " ".join(tamil_rom(p) for p in txt.split()) or None
    except Exception:
        return None
    return None


def build_kas(L, video, name="", voice="male", media=None, media_dur=None):
    group, phon = kas_language(name or Path(video).stem, L)
    tpl = HERE / "templates" / ("kas_template_pinyin.kas" if group != "latin" else "kas_template.kas")
    if not tpl.exists():
        tpl = HERE / "templates" / "kas_template.kas"
    doc = json.loads(tpl.read_text(encoding="utf-8-sig"))
    lyr = doc["lyrics"][0]
    duet_rows = voice == "duet" and any(l.get("voice") for l in L)
    if duet_rows:
        voice = "male"                                     # default colour blue; women / both by singer below
        if not lyr.get("actors"):
            try:                                           # the singers as in the team's template
                t2 = json.loads((HERE / "templates" / "kas_template_pinyin.kas").read_text(encoding="utf-8-sig"))
                lyr["actors"] = t2["lyrics"][0]["actors"]
            except Exception:
                duet_rows = False
        if duet_rows:
            # the labels in the song's language (Malay: L : / P : / Bersama ：, as the team writes them)
            labs = duet_labels(name)
            for act in lyr.get("actors", []):
                key = {0: "both", 1: "female", 2: "male"}.get(act.get("id"))
                if not key:
                    continue
                lab = labs[key]
                m_ = re.match(r"^(.*?)(\s*[:：])$", lab)
                word, colon = (m_.group(1), m_.group(2)) if m_ else (lab, "")
                act["name"] = lab
                try:
                    act["element"]["element"] = [{"words": word}] + ([{"string": colon}] if colon else [])
                except (KeyError, TypeError):
                    pass
    st, cfg = lyr["style"], KAS_STYLE[group]
    st["font.family"], st["font.size"] = cfg["font"], float(cfg["size"])
    st["layout.row1.offset.x"], st["layout.row1.offset.y"] = map(float, cfg["row1"])
    st["layout.row2.offset.x"], st["layout.row2.offset.y"] = map(float, cfg["row2"])
    for m in lyr.get("modules", []):
        if m.get("type") == "effects":
            m.setdefault("style", {})["font.fill.color"] = [{"color": abgr(KAS_VOICE_RGB.get(voice, KAS_VOICE_RGB["male"])),
                                                              "pos": 0.0}]
        if m.get("type") == "signals" and voice in ("male", "female"):
            # SAYATOO's countdown lights: blue for a man, red for a woman (a duet keeps the template colours)
            c = [{"color": abgr(KAS_VOICE_RGB[voice]), "pos": 0.0}]
            s_ = m.setdefault("style", {})
            for key in ("lit.fill.color", "lit.1.fill.color", "lit.2.fill.color", "lit.3.fill.color"):
                s_[key] = c
    rows = []
    for i, l in enumerate(L):
        units = []
        for w in l["words"]:
            us = kas_units(w, l["start"])
            # (text, start, end, space after?) — a space the lyrics have stays, e.g. between Chinese phrases
            units += [(t, s, e, j == len(us) - 1 and w["text"].endswith(" ")) for j, (t, s, e) in enumerate(us)]
        if not units:
            continue
        if phon == "th":
            units = thai_kas_units(units)
        r0 = units[0][1]
        # readings with the whole line in view (Chinese context, Japanese phrases); one per single-character unit
        ja = [None] * len(units)
        if phon:
            single = [u[0] if len(u[0]) == 1 else " " for u in units]
            rd = phonetic_for_chars(single, phon)
            ja = [r if len(u[0]) == 1 else None for r, u in zip(rd, units)]
        els, prev_word, prev_space = [], None, False
        for ui, (txt, s, e, sp) in enumerate(units):
            if prev_word is not None and prev_space:          # a space only where the lyrics have one
                els.append({"string": " "})
            prev_space = sp
            el = {"duration": max(10, e - s), "words": txt}
            if s - r0 > 0:
                el["offset_time"] = s - r0
            if phon:
                ro = ja[ui] if len(txt) == 1 else kas_phonetic(txt, phon)
                el["phonetic"] = {"element": [{"words": ro}]} if ro else None
            els.append(el)
            prev_word = txt
        # flag 1 = SAYATOO shows its countdown before this row: the first row, and after a 15 s+ pause
        prev_end = L[i - 1]["end"] if i > 0 else None
        flag = 1 if not rows or (prev_end is not None and l["start"] - prev_end >= DOTS_PAUSE) else 0
        row = {"flag": flag, "lyric": {"element": els}, "start_time": r0}
        if duet_rows:
            # the team's singers: 男 ： / 女 ： / 合 ： (label shown) where the singer changes, then the same
            # colour without a label (man = the default blue, R = red, G = green)
            v_ = l.get("voice", "male")
            if l.get("label"):
                row["actor"] = {"male": 2, "female": 1}.get(v_, 0)
            elif v_ == "female":
                row["actor"] = 4
            elif v_ not in ("male", "female"):
                row["actor"] = 3
        # (solo songs: no singer on the rows — every row used to get singer 0, "合 ：")
        rows.append(row)
    lyr["rows"] = rows
    r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                       env=ENV, capture_output=True, text=True)
    try:
        dur = int(round(float(r.stdout.strip()) * 1000))
    except ValueError:
        dur = int(round(L[-1]["end"] * 1000)) + 5000
    if media_dur:
        dur = int(round(media_dur * 1000))
    doc["project_race"] = "made automatically by Project Race 3.4"
    ps = doc.setdefault("project_setting", {})
    ps["duration"] = dur
    try:
        # the video 卡拉字幕精灵 opens with this .kas: the MV, or — when the MV's start was cut off — the
        # "(无字幕)" video, which has the same (shorter) timeline as these lyrics
        prod = ps["media_script"]["playlists"][0]["producers"][0]
        prod["duration"], prod["filename"] = dur, str(Path(media or video).resolve())
    except (KeyError, IndexError, TypeError):
        pass
    # written like the hand-made files: tab indents, "key" : value, \u escapes, BOM
    return "﻿" + json.dumps(doc, indent="\t", separators=(",", " : "), sort_keys=True, ensure_ascii=True)


NAME_RE = re.compile(r"\S.*\s[-–]\s.*\S\s[-–]\s.*\S")      # Singer - Song Name - Language


def song_folder(video, name):
    """Every finished song in a folder of its own, named like the delivery ("Singer - Song - Language"),
    next to the video. Not nested again when the video already sits in such a folder (or in the Inbox)."""
    video = Path(video)
    clean = re.sub(r'[<>:"/\\|?*]', " ", name or video.stem).strip().rstrip(". ") or video.stem
    parent = video.parent
    if parent.name == clean or "Inbox" in parent.parts or os.environ.get("RACE_NO_FOLDER") == "1":
        return parent
    return parent / clean


_MALAY_W = set("aku kau ku engkau dia kita kami mereka yang tak tidak dan ini itu untuk dengan sudah dah "
               "cinta hati sayang lagi akan pada bila mana apa saja hanya walau tiada ada semua rasa kini "
               "dari ke di jangan boleh mahu mau perlu".split())
_ENGLISH_W = set("the and you i to my me is it of in that your on for be with this we all what so "
                 "don't can't i'm love baby oh know just like no".split())


def lyrics_language_name(lines):
    """The team's language word for the folder / file name, guessed from the lyrics themselves."""
    text = " ".join(lines)
    if KANA_RE.search(text):
        return "日语"
    if HANGUL_RE.search(text):
        return "韩语"
    if THAI_RE.search(text):
        return "泰语"
    if HAN_RE.search(text):
        return "华语"
    ws = re.findall(r"[a-z']+", text.lower().replace("’", "'"))
    ms = sum(w in _MALAY_W for w in ws)
    en = sum(w in _ENGLISH_W for w in ws)
    if not ws or (ms == 0 and en == 0):
        return None
    return "马来语" if ms > en else "英语"


def delivery_name(video, lyr_path, lines=None):
    """Handbook naming 'Singer – Song Name – Language': from the lyrics file, else the song folder,
    else made from the video's own name ("Sarah Suhairi - Tak Perlu Rasa (Official Music Video)" ->
    "SARAH SUHAIRI - TAK PERLU RASA - 马来语", the language guessed from the lyrics)."""
    for cand in (Path(lyr_path).stem, Path(video).parent.name, Path(video).stem):
        clean = re.sub(r"\s*#\w+", "", cand).strip()
        if cand == Path(video).stem and not re.search(r"\s[-–]\s*(\S*语|english|malay|chinese|japanese|korean|thai)\s*$",
                                                     clean, re.I):
            continue                                  # a video name only counts when it ends with the language
        # "New 文本文档 (2) - Copy - Copy" looks like Singer - Song - Language but is just a default file name
        if re.search(r"文本文档|新建|new text document|\bcopy\b|副本|untitled|lyrics?\b|歌词", clean, re.I):
            continue
        if NAME_RE.fullmatch(clean):
            return clean
    stem = Path(video).stem
    clean = re.sub(r"\s*[(\[【（][^)\]】）]*(official|music|video|mv|lyric|audio|hd|4k|visuali[sz]er|live)"
                   r"[^)\]】）]*[)\]】）]", "", stem, flags=re.I)
    clean = re.sub(r"\s*\b(official\s+)?(music\s+video|lyric\s+video|mv|m/v)\s*$", "", clean, flags=re.I)
    clean = re.sub(r"\s+", " ", clean).strip(" -_")
    lang = lyrics_language_name(lines or [])
    # K-pop / J-pop style: ENHYPEN (엔하이픈) 'I Want You' Official MV, IU(아이유) _ 'Love wins all', 宇多田「First Love」
    m = re.match(r"^(.+?)\s*[_|]?\s*['‘\"“「『](.+?)['’\"”」』]", clean)
    if m and lang and " - " not in clean:
        artist = re.sub(r"\s*[(（][^)）]*[)）]", "", m.group(1)).strip(" _-|")   # (엔하이픈): the same name again
        title = m.group(2).strip()
        if artist and title:
            return f"{artist.upper()} - {title.upper()} - {lang}"
    if not clean or not lang or " - " not in clean:
        return stem
    return f"{clean.upper()} - {lang}"


def song_start(work, L, music_db=-30.0, min_gap=1.0, min_cut=2.0, lead=0.3):
    """Where the song itself begins in a music video that has something else first (Studio, Dec 2026): a
    story scene, people talking, silence, a label's logo jingle. Only that goes; the song's own intro (前奏)
    always stays. The song's music is followed back from the first sung line through the separated
    instrumental track: short dips are part of the song, a gap of min_gap s without music (music_db under
    the song's loudness) ends it. Music playing under talking counts as the song. Never later than just
    before the first sung word (a song that opens a cappella is never cut into). None = nothing to cut.
    (DIIV - DARE ME: 0-7.7 s voices with no music, cut; 7.7-48 s 前奏, kept.)"""
    import wave
    import numpy as np
    if not L or not L[0]["words"]:
        return None
    inst = Path(work) / "htdemucs" / "audio" / "no_vocals.wav"
    if not inst.exists():
        return None
    with wave.open(str(inst)) as f:
        sr, ch = f.getframerate(), f.getnchannels()
        x = np.frombuffer(f.readframes(f.getnframes()), np.int16).astype(np.float32)
    if ch > 1:
        x = x.reshape(-1, ch).mean(1)
    hop = sr // 10                                             # 0.1 s steps
    n = len(x) // hop
    if not n:
        return None
    e = np.sqrt((x[:n * hop].reshape(n, hop) ** 2).mean(1))
    db = 20 * np.log10(e / (np.sqrt((x ** 2).mean()) + 1e-9) + 1e-9)
    music = db > music_db
    first = min(w["start"] for w in L[0]["words"])
    k = min(n - 1, int(first * 10))
    need = int(min_gap * 10)
    start = k
    quiet = 0
    while k > 0:
        k -= 1
        if music[k]:
            start, quiet = k, 0
        else:
            quiet += 1
            if quiet >= need:
                break
    t = max(0.0, min(start / 10 - lead, first - 0.5))
    t = max(t, talk_scene_end(work, first, db) or 0.0)
    return round(t, 2) if t >= min_cut else None


def talk_scene_end(work, first, inst_db, voice_db=-20.0, min_talk=20.0, look=60.0, min_quiet=3.0, softer=2.0):
    """A story scene with people talking over quiet background music before the song (THE RED CLAY STRAYS -
    IF I DIDN'T KNOW YOU: 0-94 s talking, the song from 94.5 s, first line 1:38): the voice track has a lot of
    voice (min_talk s within the look s before it stops) that is not in the lyrics, no voice at all in the
    last min_quiet s before the first sung word, and the music under it is softer (softer dB) than the song's
    music after. Returns just after the talking stops, or None. Oohs / ad-libs over the song's own 前奏 run
    right up to the singing, so they stay (checked on 76 songs: only this one changed)."""
    import wave
    import numpy as np
    voc = Path(work) / "htdemucs" / "audio" / "vocals.wav"
    if not voc.exists():
        return None
    with wave.open(str(voc)) as f:
        sr, ch = f.getframerate(), f.getnchannels()
        x = np.frombuffer(f.readframes(f.getnframes()), np.int16).astype(np.float32)
    if ch > 1:
        x = x.reshape(-1, ch).mean(1)
    hop = sr // 10
    n = min(len(x) // hop, len(inst_db))
    if not n:
        return None
    e = np.sqrt((x[:n * hop].reshape(n, hop) ** 2).mean(1))
    vdb = 20 * np.log10(e / (np.sqrt((x ** 2).mean()) + 1e-9) + 1e-9)
    k1 = min(n, int((first - 0.3) * 10))
    act = np.where(vdb[:k1] > voice_db)[0]
    if not len(act):
        return None
    kv = int(act[-1]) + 1                                        # the talking stops here
    if first - kv / 10 < min_quiet:
        return None                                              # voice right up to the singing: the song's own
    w0 = max(0, kv - int(look * 10))
    if (vdb[w0:kv] > voice_db).sum() < min_talk * 10:
        return None
    kf = int(first * 10)
    song = inst_db[kf:kf + 300]
    if len(song) < 50 or np.median(inst_db[w0:kv]) > np.median(song) - softer:
        return None
    return round(min(kv / 10 + 0.3, first - 0.5), 2)


def shift_report_times(rows, dt):
    """Report lines with their m:ss times moved dt seconds earlier (into the video with its start cut off)."""
    if not dt:
        return rows

    def fix(m):
        t = max(0.0, int(m.group(1)) * 60 + int(m.group(2)) + (float("0." + m.group(3)) if m.group(3) else 0) - dt)
        return f"{int(t // 60)}:{int(t % 60):02d}" + (f".{int(t % 1 * 10)}" if m.group(3) else "")
    return [re.sub(r"\b(\d{1,2}):(\d{2})(?:\.(\d))?\b", fix, r) for r in rows]


def shift_lines(L, dt):
    """Screen lines with every time moved by dt seconds."""
    out = []
    for l in L:
        ws = [dict(w, start=w["start"] + dt, end=w["end"] + dt) for w in l["words"]]
        out.append(dict(l, words=ws, start=l["start"] + dt, end=l["end"] + dt))
    return out


def song_end(work, L, quiet_db=-25.0, min_quiet=1.0, min_after=3.0):
    """Where the song is over in a music video that goes on after it (end credits with other music, story
    scenes): the first real silence (1 s, 25 dB under the song) after the last lyric line — the team cut
    there by hand (JOHN MICHAEL HOWELL - STORY OF A WARRIOR: song over at 2:09, credits until 2:52, cut at
    2:10). None when the song plays to the end of the video."""
    import wave
    import numpy as np
    if not L or not L[-1]["words"]:
        return None
    with wave.open(str(Path(work) / "audio.wav")) as f:
        sr, ch = f.getframerate(), f.getnchannels()
        x = np.frombuffer(f.readframes(f.getnframes()), np.int16).astype(np.float32)
    if ch > 1:
        x = x.reshape(-1, ch).mean(1)
    hop = sr // 10                                             # 0.1 s steps
    n = len(x) // hop
    if not n:
        return None
    e = np.sqrt((x[:n * hop].reshape(n, hop) ** 2).mean(1))
    db = 20 * np.log10(e / (np.sqrt((x ** 2).mean()) + 1e-9) + 1e-9)
    dur = n / 10
    last = max(w["end"] for l in L for w in l["words"])
    f0 = int(last * 10)
    need = int(min_quiet * 10)
    alt = song_end_music(work, last, db)
    first = _song_end_silence(db, n, dur, f0, need, quiet_db, min_after)
    cuts = [c for c in (first, alt) if c]
    return min(cuts) if cuts else None


def song_end_music(work, last, full_db, quiet_db=-38.0, min_after=8.0, after_word=1.0, loud_share=0.05):
    """A music video that goes on almost silent after the song (a quiet closing scene, an empty frame):
    from the last sung word on, the first moment after which the sound stays nearly silent (38 dB under the song,
    allowing a few short noises: under loud_share of the rest) to the end, for at least 8 s — cut just after it (a song's soft fade-out is louder and stays).
    (RICKY MONTGOMERY - MR LOVERMAN: 58 s nearly silent after the song.) The song's own 尾奏, loud music
    to the end (FLORENCE - NEVER LET ME GO, TOOL - SCHISM), is never cut."""
    import numpy as np
    n = len(full_db)
    dur = n / 10
    k0 = int((last + after_word) * 10)
    if k0 >= n:
        return None
    loud = (full_db[k0:] > quiet_db).astype(np.float32)
    # share of loud moments from each point to the end
    tail_share = np.cumsum(loud[::-1])[::-1] / np.arange(len(loud), 0, -1)
    ok = np.where(tail_share <= loud_share)[0]
    if not len(ok):
        return None
    k = k0 + int(ok[0])
    cut = k / 10 + 0.3
    return round(cut, 2) if dur - cut >= min_after else None


def _song_end_silence(db, n, dur, f0, need, quiet_db, min_after):
    k = f0
    while k < n:
        if db[k] < quiet_db:
            j = k
            while j < n and db[j] < quiet_db:
                j += 1
            if j - k >= need:
                cut = k / 10 + 0.3                                 # just into the silence (the last note dies away)
                if dur - cut >= min_after and (db[j:] > quiet_db).any():
                    return round(cut, 2)                           # something more comes after: cut it off
                return None                                        # silence to the end: nothing to cut
            k = j
        else:
            k += 1
    return None


def write_ktv_files(a, L, video, audio, inst, outdir, name):
    """<name>.kas + <name> - 1.mp3 (original singer) + <name> - 2.mp3 (music only), next to the video."""
    step("Making the KTV files (.kas lyrics + 1/2 mp3)")
    stem = name
    kas = kas_name(outdir / f"{stem}.kas")
    # 卡拉字幕精灵 opens the "(无字幕)" video: the same timeline as the .kas (also when the MV's start was
    # cut off), and H.264, which it can play — many downloaded MVs are AV1 / VP9, which it shows as nothing
    media = media_dur = None
    ts_ = float(getattr(a, "trim_start", None) or 0.0)
    if not getattr(a, "no_render", False) and os.environ.get("RACE_CLEAN", "1") == "1":
        media = Path(outdir) / f"{name} (无字幕).mp4"
        try:
            r_ = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                 str(video)], env=ENV, capture_output=True, text=True)
            full = float(r_.stdout.strip())
        except Exception:
            full = L[-1]["end"] + ts_ + 5.0
        media_dur = getattr(a, "trim_end", None) or max(1.0, full - ts_)
    kas.write_text(build_kas(L, video, name, a.voice, media=media, media_dur=media_dur), encoding="utf-8")
    print(f"  Lyric colour: {a.voice} ({'blue' if a.voice == 'male' else 'red' if a.voice == 'female' else 'green'})")
    made = [kas]
    made += write_ktv_mp3s(a, video, audio, inst, outdir, stem)
    for p in made:
        print(f"  {p.name}")
    return made


def write_ktv_mp3s(a, video, audio, inst, outdir, stem, again=False):
    """<stem> - 1.mp3 (original singer) + - 2.mp3 (music only) from this video's sound, on the .kas timeline
    (start / outro cut as the video). again: made new over the old ones (a video the team cut since)."""
    made = []
    inst_src, orig_src, il, ol_ = choose_audio(a, video, audio, inst)
    for k, (kind, fmt) in KAS_AUDIO.items():
        src, late = (orig_src, ol_) if kind == "orig" else (inst_src, il)
        late += float(getattr(a, "trim_start", None) or 0.0)      # the same start as the shorter video
        final = outdir / f"{stem} - {k}.mp3"
        if final.exists() and not again:
            print(f"  {final.name} is already there: kept as it is")
            continue
        out = final.with_name(final.stem + " new.mp3") if again else final
        cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error"]
        if late > 0.005:
            cmd += ["-ss", f"{late:.4f}"]
        cmd += ["-i", Path(src).resolve()]
        af = (f"adelay={int(round(-late * 1000))}:all=1," if late < -0.005 else "") + audio_boost(a, orig_src)
        if af:
            cmd += ["-af", af.rstrip(",")]
        if getattr(a, "trim_end", None):
            cmd += ["-t", f"{a.trim_end:.2f}"]                     # same length as the video (outro cut off)
        cmd += ["-vn", "-c:a", "libmp3lame", *fmt, out]
        run(cmd, f"Making {final.name}")
        if out != final:
            for _ in range(10):
                try:
                    os.replace(out, final)
                    break
                except OSError:
                    time.sleep(1)
            else:
                print(f"  ⚠ {final.name} is open somewhere: the new one is {out.name}")
                final = out
        made.append(final)
    return made


def render_edited_ass(a, video, ass_path, t0):
    """Make the karaoke video from a lyric file you edited yourself (e.g. in Aegisub):
    no timing AI, your .ass is burned in exactly as it is."""
    text = None
    for enc in ("utf-8-sig", "utf-16", "gb18030"):
        try:
            text = ass_path.read_text(encoding=enc)
            if "[Events]" in text:
                break
        except (UnicodeError, ValueError):
            continue
    if not text or "[Events]" not in text or "Dialogue:" not in text:
        sys.exit(f"✖ {ass_path.name} doesn't look like a lyric (.ass) file: no [Events] / Dialogue lines in it.")
    print(f"Song: {video.stem}   Using your edited lyrics: {ass_path.name}")
    h = hashlib.sha1(f"{video.name}|{video.stat().st_size}".encode()).hexdigest()[:8]
    work = HERE / "work" / f"{re.sub(r'[^A-Za-z0-9_-]+', '_', video.stem)[:40]}_{h}"
    work.mkdir(parents=True, exist_ok=True)
    # the new video goes into the folder the edited lyrics are in (the song's own folder)
    outdir = Path(a.out).expanduser() if a.out else ass_path.parent
    outdir.mkdir(parents=True, exist_ok=True)
    audio_file = Path(a.audio_file).expanduser() if a.audio_file else None
    if audio_file and not audio_file.exists():
        sys.exit(f"✖ Audio file not found: {audio_file}")
    audio = extract_audio(video, work, audio_file)
    _, inst = separate(audio, work, a.device)
    pick_font(work)  # puts the lyric font where the renderer finds it
    # rendered under its own name, so the automatic lyrics.ass is left alone
    (work / "edited.ass").write_text(text, encoding="utf-8")
    out = outdir / f"{video.stem} karaoke edited.mp4"
    render_with_audio(a, video, work, audio, inst, out, sub_file="edited.ass")
    print(f"\n✔ Done in {(time.time() - t0) / 60:.1f} min")
    print(f"  Video:   {out}")
    print("  Your lyrics were used exactly as edited (no LYRICS CHECK for edited files).")


# ---------------------------------------------------------------- main
RAW_REMAKE_KEYS = ("name", "title", "artist", "voice", "maker", "composer", "lyricist", "card_lang", "cover_subs", "video_text",
                   "audio", "max_height", "no_card", "no_logo", "size", "position", "layout", "trim_start")


def kas_to_lines(path):
    """Screen lines from a .kas (the team's timing, e.g. after fixing it in 卡拉字幕精灵): one line per row,
    each word / character with its own start and end. Rows the editor left without times are spread
    evenly between the rows around them."""
    d = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    rows, row_cols, row_labs = [], [], []

    def fill_col(mods):
        for m in mods or []:
            if m.get("type") == "effects":
                cc = (m.get("style") or {}).get("font.fill.color")
                if cc:
                    v = int(cc[0]["color"])
                    return f"#{v & 255:02X}{(v >> 8) & 255:02X}{(v >> 16) & 255:02X}"     # stored as ABGR
        return None
    for blk in d.get("lyrics", []):
        # singers ("actors": 男 / 女 / 合 …) with their own colour; a row without an actor is sung by the
        # same singer as the row before; an actor without its own colour uses the lyrics' main colour
        main_col = fill_col(blk.get("modules"))
        actor_col = {a_.get("id"): fill_col(a_.get("modules")) or main_col for a_ in blk.get("actors", []) or []}
        # the singer's name shown in front of the row where that singer starts ("女 ：", "合 ："), if visible
        actor_lab = {a_.get("id"): (a_.get("name") or "").strip()
                     for a_ in blk.get("actors", []) or [] if (a_.get("style") or {}).get("actor.visible", True)}
        cur_col = main_col
        for r in blk.get("rows", []):
            lab = None
            if r.get("actor") is not None:
                cur_col = actor_col.get(r["actor"], main_col)
                lab = actor_lab.get(r["actor"]) or None
            els = r.get("lyric", {}).get("element", [])
            st = r.get("start_time")
            ws = []
            lead = ""                                 # symbols before the row's first word, e.g. "("
            for i, e in enumerate(els):
                if "words" not in e or not str(e.get("words", "")).strip():
                    if not ws and "words" not in e:
                        lead += str(e.get("string", "") or "").lstrip()
                    continue
                # the untimed symbols after the word (SAYATOO keeps them apart: "s" + "***", "Smokin" + "' ")
                # stay with it — they were dropped, so "s***" showed as "s" and "Smokin'" as "Smokin"
                tail = ""
                for x in els[i + 1:]:
                    if "words" in x and str(x.get("words", "")).strip():
                        break
                    tail += str(x.get("string", x.get("words", "")) or "")
                space = tail[-1:].isspace() if tail else False
                tail = re.sub(r"\s+", " ", tail).rstrip()      # "go" + " '" + "cause": go 'cause
                s = e.get("offset_time", 0) if st is not None and e.get("duration") is not None else None
                ph_el = e.get("phonetic")
                ph_txt = None
                if isinstance(ph_el, dict):
                    ph_txt = "".join(x.get("words", x.get("string", "")) or "" for x in ph_el.get("element", []) or []).strip()
                ws.append({"text": (lead if not ws else "") + e["words"] + tail + (" " if space else ""),
                           "s": None if s is None else (st + s) / 1000,
                           "e": None if s is None else (st + s + e["duration"]) / 1000,
                           "phon": ph_txt, "has_phon": "phonetic" in e})
            if ws:
                ws[-1]["text"] = ws[-1]["text"].rstrip()
                rows.append(ws)
                row_cols.append(cur_col)
                row_labs.append(lab)
    # rows / words without times: spread between the neighbours
    for i, ws in enumerate(rows):
        if all(w["s"] is not None for w in ws):
            continue
        prev_end = next((w["e"] for r in reversed(rows[:i]) for w in reversed(r) if w["e"] is not None), 0.0)
        next_start = next((w["s"] for r in rows[i + 1:] for w in r if w["s"] is not None), prev_end + 2.0)
        a_, b_ = prev_end + 0.05, max(prev_end + 0.3, next_start - 0.05)
        for k, w in enumerate(ws):
            if w["s"] is None:
                w["s"] = a_ + (b_ - a_) * k / len(ws)
                w["e"] = a_ + (b_ - a_) * (k + 1) / len(ws)
    L = []
    several = len({c_ for c_ in row_cols if c_}) > 1
    for ws, col_, lab_ in zip(rows, row_cols, row_labs):
        words = []
        for w in ws:
            wd = {"text": w["text"], "start": w["s"], "end": max(w["e"], w["s"] + 0.03), "score": 1.0}
            if w.get("has_phon"):
                wd["phon"] = w.get("phon")           # the pinyin / romaji the team wrote (None = none)
            words.append(wd)
        L.append({"text": "".join(w["text"] for w in words).strip(), "words": words,
                  "start": words[0]["start"], "end": words[-1]["end"], "score": 1.0,
                  "color": col_ if several else None,        # own colour only when singers differ
                  "label": (lab_ + ("" if lab_.endswith(("：", ":", " ")) else " ")) if lab_ else None})
    L.sort(key=lambda l: l["start"])
    return L


def kas_colour(path):
    """The sung colour set in a .kas (effects module, font fill): '#RRGGBB' and the singer it means
    (male blue / female red / duet green, the nearest), or (None, None)."""
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        for blk in d.get("lyrics", []):
            for m in blk.get("modules", []):
                if m.get("type") == "effects":
                    v = int(m["style"]["font.fill.color"][0]["color"])
                    r, g, b = v & 255, (v >> 8) & 255, (v >> 16) & 255          # stored as ABGR
                    voice = min(KAS_VOICE_RGB, key=lambda k: sum((x - y) ** 2 for x, y in
                                                                  zip(KAS_VOICE_RGB[k], (r, g, b))))
                    return f"#{r:02X}{g:02X}{b:02X}", voice
    except Exception:
        pass
    return None, None


def clean_cut(mv, clean):
    """How many seconds of the MV's start the "(无字幕)" video leaves out (its sound matched against the MV's),
    or None when they don't match clearly."""
    import numpy as np

    def snd(p, t):
        raw = subprocess.run([FFMPEG, "-v", "error", "-t", str(t), "-i", str(p), "-map", "0:a:0", "-ac", "1", "-ar", "4000",
                              "-f", "f32le", "-"], env=ENV, capture_output=True).stdout
        return np.frombuffer(raw, np.float32)
    x, y = snd(mv, 240), snd(clean, 60)
    if len(x) < 4000 * 10 or len(y) < 4000 * 10:
        return None
    n = 1 << int(np.ceil(np.log2(len(x) + len(y))))
    c = np.fft.irfft(np.fft.rfft(x, n) * np.conj(np.fft.rfft(y, n)), n)
    c = np.abs(c[:len(x)])                                  # the clean video starts this far into the MV
    k = int(c.argmax())
    if c[k] < 6 * (np.median(c) + 1e-9):
        return None
    return round(k / 4000, 2)


def pick_remake_video(a, video, work, first_card, force_mv=False):
    """A remake is made on the song's "(无字幕)" video (on the .kas's timeline; card, logo, cut start and erased
    MV lyrics already in it): only the lyrics are put on it. But when the opening card must change (作曲 / 作词
    added since, 字幕制作 ...) its old card can't be taken off: then the MV is used and the card made again,
    with the MV's start cut off exactly where the "(无字幕)" video starts (matched by their sound).
    Returns (video, work)."""
    clean = Path(a.clean_video) if getattr(a, "clean_video", "") else None
    if getattr(a, "from_clean", False):
        clean = Path(video)                               # the MV is gone: only the (无字幕) video is there
    if not clean or not clean.exists():
        return video, work
    norm = lambda v: re.sub(r"\s+", "", str(v or "")).upper()
    now = {"name": a.name, "composer": a.composer, "lyricist": a.lyricist, "maker": a.maker}
    same = first_card is not None and all(norm(first_card.get(k)) == norm(now[k]) for k in now)
    # the logo is in the (无字幕) video too: a new logo since (or a song made before logos were noted) -> the MV
    if same and not getattr(a, "no_logo", False) and (first_card.get("logo") or "") != logo_id():
        same = False
        print("  The logo changed since the first video")
    # the 字幕制作 line carries the month (CLD_<maker>_1226): remade in a later month, the card gets that month
    # (the team's rule, Dec 2026). Songs made before the month was noted: the (无字幕) video's own file date
    if same and now["maker"]:
        old = first_card.get("card_date")
        if not old:
            import datetime
            old = datetime.date.fromtimestamp(clean.stat().st_mtime).strftime("%m%y")
        if old != card_date():
            same = False
            print(f"  The card's month is {old}, now {card_date()}: the card is made again with this month")
    # black bars with words on them / the MV's own logos (cut off / blurred since Dec 2026): a (无字幕) video
    # made before has them in its picture for good -> made from the MV, so they are dealt with this time
    if same and not force_mv and Path(video).resolve() != clean.resolve() \
            and os.environ.get("RACE_TEXT_BARS", "1") == "1" and os.environ.get("RACE_NO_BARS") != "1":
        try:
            W_, H_ = probe_size(video)
            b_ = detect_bars(video, W_, H_)
            if getattr(detect_bars_rows, "text_band", False):
                same = False
                print("  The MV has black bars with words on them: made from the MV, so they are cut off")
            elif detect_logos(video, W_, H_, b_):
                same = False
                print("  The MV has a logo of its own: made from the MV, so it is blurred")
        except Exception:
            pass
    use_clean = (same and not force_mv) or Path(video).resolve() == clean.resolve()
    if not use_clean:
        cut = clean_cut(video, clean)
        if cut is None:
            print("  (couldn't match the MV to the (无字幕) video: made from the (无字幕) video, its card stays)")
            use_clean = True
        else:
            a.trim_start = cut if cut >= 0.05 else None
            a.new_clean = clean                           # its (无字幕) video gets the new card too
            why = "The song's start moved" if force_mv and same else "The opening card changed since the first video"
            print(f"  {why}: made from the MV again, its first {cut:.2f} s cut off (as the (无字幕) video)")
            return video, work
    if not same and first_card is not None:
        print("  ⚠ The opening card can't change (the MV isn't there): the (无字幕) video's card stays")
    a.trim_start = None
    a.no_card = True
    a.no_logo = True
    os.environ["RACE_ERASE"] = "0"
    os.environ["RACE_NO_BARS"] = "1"
    h = hashlib.sha1(f"{clean.name}|{clean.stat().st_size}".encode()).hexdigest()[:8]
    work = HERE / "work" / f"{re.sub(r'[^A-Za-z0-9_-]+', '_', clean.stem)[:40]}_{h}"
    work.mkdir(parents=True, exist_ok=True)
    print("  Made from the (无字幕) video: only the lyrics are put on it (its card, logo and start stay as they are)")
    return clean, work


def other_video_timeline(L, kas_path, video, run):
    """The .kas of a song whose video file changed since its first run (the team cut the MV at the start / end):
    the new video's place in the old one is found by their sound. A .kas still on the old video's timeline
    (its rows at the times of the first run's .kas) is moved onto the new one; a .kas already fixed on the new
    video (in SAYATOO) is used as it is. Lines before the new video's start are dropped."""
    old_src = Path(run["video"]) if run.get("video") and Path(run["video"]).exists() \
        and Path(run["video"]).resolve() != Path(video).resolve() else Path(run["work"]) / "audio.wav"
    if not old_src.exists():
        return L
    at = clean_cut(old_src, video)                  # the new video starts this far into the old one
    if at is None:
        print("  (couldn't match this video to the earlier one by sound: the .kas times are used as they are)")
        return L
    run["cut_at"] = at
    delta = round(run["trim"] - at, 2)              # a time of the first run's .kas, on the new video
    if abs(delta) < 0.1:
        return L
    old_kas = None
    od = Path(run.get("outdir") or "")
    for c in ([od / f"{run.get('name')}.kas"] if run.get("name") else []) + sorted(od.glob("*.kas")) if od.is_dir() else []:
        if c.exists() and c.resolve() != kas_path.resolve():
            old_kas = c
            break
    on_old = None
    if old_kas is not None:
        norm = lambda t: re.sub(r"\W+", "", t).lower()
        old_t = {}
        for l in kas_to_lines(old_kas):
            old_t.setdefault(norm(l["text"]), []).append(l["start"])
        d0, d1 = 0, 0
        for l in L:
            for t in old_t.get(norm(l["text"]), []):
                d0 += abs(l["start"] - t) < 1.0
                d1 += abs(l["start"] - (t + delta)) < 1.0
        on_old = d0 > d1 if d0 + d1 else None
    elif Path(kas_path).stat().st_mtime < Path(video).stat().st_mtime:
        on_old = True                               # the .kas is older than the cut video
    if not on_old:
        print(f"  The video was cut since the first run (it starts {at:.2f} s into the old one); "
              f"your .kas already fits it")
        return L
    L = [l for l in shift_lines(L, delta) if l["words"] and l["words"][0]["start"] >= 0]
    print(f"  ✂ The video was cut since the first run (it starts {at:.2f} s into the old one): "
          f"the .kas lines moved {delta:+.2f} s onto it")
    return L


def render_from_kas(a, video, kas_path, t0):
    """Make the video again from a .kas the team edited: the .kas timing is used exactly, with the same
    look as the first time (opening card, logo, colours — remembered in '... karaoke project.json')."""
    kas_path = Path(kas_path)
    h = hashlib.sha1(f"{video.name}|{video.stat().st_size}".encode()).hexdigest()[:8]
    work = HERE / "work" / f"{re.sub(r'[^A-Za-z0-9_-]+', '_', video.stem)[:40]}_{h}"
    work.mkdir(parents=True, exist_ok=True)
    # the settings of the first run: kept with this video's AI work (any .kas name / place works), else a
    # "... karaoke project.json" next to the .kas, next to the video or in the song folders beside it
    found = []
    try:
        found.append(json.loads((work / "remake.json").read_text(encoding="utf-8")))
    except Exception:
        # the same video file renamed since the first run (理想混蛋 - 大概也只能是想念 -> 思念): its first run
        # is found by the old name + this file's size, so the intro cut there (trim_start 18.7 s) is used
        # again — without it every line came 18 s early. The new name is kept.
        try:
            size_ = video.stat().st_size
            for rj in (HERE / "work").glob("*/remake.json"):
                r_ = json.loads(rj.read_text(encoding="utf-8"))
                old_ = Path(r_.get("video", "")).name
                if not old_ or old_ == video.name:
                    continue
                h2 = hashlib.sha1(f"{old_}|{size_}".encode()).hexdigest()[:8]
                if rj.parent.name.endswith("_" + h2):
                    print(f"  Same video as the earlier run of {Path(old_).stem} (renamed since): its settings"
                          + (f", start cut {r_['trim_start']:.1f} s" if r_.get("trim_start") else ""))
                    found.append({k_: v_ for k_, v_ in r_.items() if k_ not in ("outdir", "video", "name", "title")})
                    break
        except Exception:
            pass
    projs = sorted(kas_path.parent.glob("* karaoke project.json")) + \
        sorted(Path(video).parent.glob("* karaoke project.json")) + \
        sorted(Path(video).parent.glob("*/* karaoke project.json"))
    for pj in projs:
        try:
            r_ = json.loads(pj.read_text(encoding="utf-8")).get("remake") or {}
            if r_ and Path(r_.get("video", "")).name == Path(video).name:
                r_.setdefault("outdir", str(pj.parent))   # songs made before "outdir" was saved
                found.append(r_)
        except Exception:
            continue
    # a different video file of the same song (re-encoded / trimmed, the song folder already moved away):
    # the opening-card settings of the earlier run of that song, found by its name (DOLLA - UGLY - 英语 made
    # from "...Official Music Video.mp4", re-made from "DOLLA - UGLY - 英语.mp4": composer, lyricist and
    # maker were lost).  Not its old folder or video.
    def _song_key(s_):
        s_ = re.sub(r"\s*[（(](pinyin|拼音)[)）]", "", str(s_), flags=re.I)
        s_ = re.sub(r"\s+(karaoke|edited)\b.*$", "", s_, flags=re.I)
        parts = [p.strip().upper() for p in re.split(r"\s+[-–]\s+", s_) if p.strip()]
        return " - ".join(parts[:2]) if len(parts) >= 2 else ""
    other_run = None
    if not any(r_.get("composer") or r_.get("lyricist") or r_.get("maker") for r_ in found):
        keys = {k_ for k_ in (_song_key(kas_path.stem), _song_key(Path(video).stem), _song_key(getattr(a, "name", "")))
                if k_}
        cands = []
        for rj in (HERE / "work").glob("*/remake.json"):
            try:
                r_ = json.loads(rj.read_text(encoding="utf-8"))
            except Exception:
                continue
            if keys & {_song_key(r_.get("name", "")), _song_key(Path(r_.get("video", "x")).stem)}:
                cands.append((rj.stat().st_mtime, r_, rj.parent))
        for _, r_, wd_ in sorted(cands, key=lambda x: -x[0])[:1]:
            # the start cut belongs to that other video, never to this one (FEBRY PUTRI - GURATAN TANGAN: the
            # MV cut at both ends by the team, the old 3.06 s cut done again -> every line 3 s off)
            other_run = {"trim": float(r_.get("trim_start") or 0.0), "outdir": r_.get("outdir") or "",
                         "video": r_.get("video") or "", "name": r_.get("name") or "", "work": wd_}
            r_ = {k_: v_ for k_, v_ in r_.items() if k_ not in ("outdir", "video", "trim_start")}
            print(f"  Opening card from the earlier run of {r_.get('name', 'this song')}")
            found.append(r_)
    # every setting from the first source that has it filled in (an empty composer never wins), and never
    # a temporary folder as the place for the new video
    saved = {}
    tmp = str(Path(os.environ.get("TEMP", "~")).expanduser()).lower()
    for r_ in found:
        for k_, v_ in r_.items():
            if k_ == "outdir" and v_ and str(v_).lower().startswith(tmp):
                continue
            if v_ not in (None, "", 0, False) and k_ not in saved:
                saved[k_] = v_
    defaults = {"voice": "male", "audio": "tracks", "max_height": 0, "size": 1.0, "position": "bottom",
                "layout": "stagger"}
    for k in RAW_REMAKE_KEYS:
        cur = getattr(a, k, None)
        if (cur in (None, "", False, 0) or cur == defaults.get(k)) and saved.get(k) not in (None, ""):
            setattr(a, k, saved[k])                     # what was used the first time, unless asked otherwise
    first_card = {k: saved.get(k) for k in ("name", "composer", "lyricist", "maker", "logo", "card_date")} if saved else None
    # no earlier run found (the MV renamed, e.g. KIT CHAN -> 陈洁仪): the maker chosen in the app, so the
    # card still has its 字幕制作 line
    if not getattr(a, "maker", "") and getattr(a, "maker_default", ""):
        a.maker = a.maker_default
        print(f"  字幕制作 from the app's choice: {MAKERS.get(str(a.maker), a.maker)}")
    L = kas_to_lines(kas_path)
    if not L:
        sys.exit("✖ No lyric rows with words found in this .kas file.")
    if other_run:
        try:
            L = other_video_timeline(L, kas_path, video, other_run)
        except Exception as ex:
            print(f"  (timeline check against the earlier video skipped: {ex})")
    if not getattr(a, "name", ""):
        # never the .kas file name ("edited"): the usual Singer - Song - Language from the video etc.
        a.name = delivery_name(video, kas_path, [l["text"] for l in L])
    if not NAME_RE.fullmatch(a.name or ""):
        # an earlier run saved the video's own name (ENHYPEN (엔하이픈) 'I Want You' Official MV): made into
        # Singer - Song - Language now, so the opening card can show the singer and look up the credits
        _dn = delivery_name(video, kas_path, [l["text"] for l in L])
        if NAME_RE.fullmatch(_dn or ""):
            a.name = _dn
    if not getattr(a, "card_lang", ""):
        _np = [p.strip() for p in re.split(r"\s+[-–]\s+", a.name or "")]
        a.card_lang = _np[-1] if len(_np) >= 3 else (lyrics_language_name([l["text"] for l in L]) or "")
    fill_credits(a)                               # composer / lyricist: looked up, else asked
    review_card(a)                                # show the opening card; change it if wanted
    # the music video's start that is not the song (a talking scene) was not cut the first time (the rule came
    # later, Studio Dec 2026): cut it now — from the MV (the (无字幕) video's card would be cut off with it)
    extra = remake_extra_cut(a, video, L)
    video, work = pick_remake_video(a, video, work, first_card, force_mv=bool(extra))
    if extra and not getattr(a, "new_clean", None):
        print("  ⚠ Can't cut it off this time: the MV isn't there (or doesn't match the (无字幕) video)")
        extra = 0.0
    if extra:
        a.trim_start = round((a.trim_start or 0.0) + extra, 2)
        L = shift_lines(L, -extra)
        print(f"  ✂ The first {extra:.1f} s of the (无字幕) video are not the song (scene, talking): cut off; "
              f"the .kas, 1/2 mp3 and (无字幕) video move with it")
    a.kas_style = kas_style(kas_path)                    # font / bold / size / spacing / rows as in the editor
    col, voice = kas_colour(kas_path)
    if col:
        # the colour in the .kas wins: female red stays red, and a colour changed in the editor is followed
        a.color, a.voice = col, voice if not (a.voice == "duet" and voice == "duet") else a.voice
    print(f"Song: {a.name}   Using the timing in your .kas: {kas_path.name}")
    # lyrics after the end of the video can never be shown (DOLLA - UGLY: a 2:19 cut of the video, lyrics
    # until 2:53 — the last 13 lines were missing)
    try:
        r_ = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                             str(video)], capture_output=True, text=True)
        vdur = float(r_.stdout.strip())
        past = [l for l in L if l["words"] and l["words"][0]["start"] >= vdur - 0.2]
        if past:
            print(f"\n⚠ THIS VIDEO IS ONLY {mmss(vdur)} LONG, but your .kas has lyrics until "
                  f"{mmss(L[-1]['words'][-1]['end'])}.")
            print(f"  The last {len(past)} line(s), from '{past[0]['text'][:30]}' at {mmss(past[0]['words'][0]['start'])}, "
                  f"cannot be shown.\n  Use the full-length video (the one the song was first made from).\n")
            try:
                (HERE / "work" / "last_warning.txt").write_text(
                    f"This video is only {mmss(vdur)} long, but the lyrics go until "
                    f"{mmss(L[-1]['words'][-1]['end'])}: the last {len(past)} line(s) are missing. "
                    f"Use the full-length video.", encoding="utf-8")
            except Exception:
                pass
    except Exception:
        pass
    if not saved:
        print("  (settings of the first run not found: singer / composer from the song name only)")
    # the new video goes into the song's folder as it is now: where the .kas is (the first run's folder may be
    # an old copy — a song moved / copied to another folder still had its remake written into the old one)
    outdir = Path(a.out).expanduser() if a.out else kas_path.parent
    outdir.mkdir(parents=True, exist_ok=True)
    audio_file = Path(a.audio_file).expanduser() if a.audio_file else None
    audio = extract_audio(video, work, audio_file)
    _, inst = separate(audio, work, a.device)
    a.trim_end = None
    T_cut = float(getattr(a, "trim_start", None) or 0.0)   # the first run cut the start: the .kas is timed for that
    if T_cut and not extra:
        print(f"  The first {T_cut:.1f} s of the music video are cut off again, as the first time")
    if os.environ.get("RACE_TRIM", "1") == "1":
        try:                                      # the music video's outro after the song is cut off
            a.trim_end = song_end(work, shift_lines(L, T_cut) if T_cut else L)
            if a.trim_end and T_cut:
                a.trim_end = round(a.trim_end - T_cut, 2)
        except Exception as ex:
            print(f"  (song-end check skipped: {ex})")
    write_video_ass(a, video, work, L)
    stem = re.sub(r"\s*\(无字幕\)$", "", video.stem)          # made from the "(无字幕)" video: the song's own name
    out = outdir / f"{stem} karaoke.mp4"
    if os.environ.get("RACE_EXTRAS", "0") == "1":
        shutil.copy(work / "lyrics.ass", outdir / f"{stem} 歌词.ass")
    new_clean = getattr(a, "new_clean", None) if not a.no_render else None
    tmp_clean = new_clean.with_name(new_clean.stem + " new.mp4") if new_clean else None
    if not a.no_render:
        render_with_audio(a, video, work, audio, inst, out, clean_out=tmp_clean)
    if tmp_clean and tmp_clean.exists():
        # the (无字幕) video with the new card (same start, so the .kas still fits it), and the first run's
        # settings with the new card: the next remake is made on it again, quickly
        for _ in range(10):
            try:
                os.replace(tmp_clean, new_clean)
                print(f"  (无字幕) video made again with the new opening card: {new_clean.name}")
                break
            except OSError:
                time.sleep(1)
        else:
            print(f"  ⚠ {new_clean.name} is open somewhere: the one with the new card is {tmp_clean.name}")
        if not a.out:
            try:
                rj = json.loads((work / "remake.json").read_text(encoding="utf-8"))
                rj.update({k: getattr(a, k, None) for k in ("name", "composer", "lyricist", "maker")})
                rj["logo"] = logo_id()
                rj["card_date"] = card_date()
                (work / "remake.json").write_text(json.dumps(rj, ensure_ascii=False, indent=1), encoding="utf-8")
            except Exception as ex:
                print(f"  (first-run settings not updated: {ex})")
    if other_run and other_run.get("cut_at") is not None and abs(other_run["cut_at"] - other_run["trim"]) >= 0.1 \
            and not a.no_render and out.exists():
        # the team cut the video since the first run: the 1/2 mp3 of the old video no longer fit — made again
        # from this video, next to the new karaoke video (the team asked for it, Dec 2026)
        print("  The video was cut since the first run: 1 / 2 mp3 (original singer / music) made again from it")
        try:
            for p_ in write_ktv_mp3s(a, video, audio, inst, outdir, stem, again=True):
                print(f"  {p_.name}")
        except Exception as ex:
            print(f"  ⚠ 1 / 2 mp3 not made again ({ex})")
    if extra and not a.no_render and out.exists():
        shift_kas_files(kas_path, outdir, stem, extra)
        if not a.out:
            try:
                rj = json.loads((work / "remake.json").read_text(encoding="utf-8"))
                rj["trim_start"] = a.trim_start
                (work / "remake.json").write_text(json.dumps(rj, ensure_ascii=False, indent=1), encoding="utf-8")
            except Exception:
                pass
    print(f"\n✔ Done in {(time.time() - t0) / 60:.1f} min — the video now follows your .kas")
    if not a.no_render:
        print(f"  NEW VIDEO:   {out}")
        try:                                      # for the launcher: open the folder the video is really in
            (HERE / "work" / "last_output.txt").write_text(str(out), encoding="utf-8")
        except Exception:
            pass


def sharpen_filter(pw, ph, cw, ch):
    """A low-resolution MV (720p or less, blown up to the 1080p video) looks soft: a light sharpening after
    the enlarging (",cas=…" for the filter chain), stronger the more it is enlarged. "" for a sharp enough
    picture, and with RACE_SHARPEN=0. (Studio, Dec 2026)"""
    if os.environ.get("RACE_SHARPEN", "1") != "1" or not ph or ch / ph < 1.4:
        return ""
    k = min(0.8, 0.35 + 0.2 * (ch / ph - 1.4))          # 720p -> 1080p: 0.37; 480p: 0.52; 360p: 0.67
    print(f"  Low-resolution MV ({pw}x{ph}): sharpened a little while enlarging it")
    return f",cas=strength={k:.2f}"


def remake_extra_cut(a, video, L):
    """Seconds at the start of the song's "(无字幕)" video that are not the song (a talking scene the first run
    did not cut), measured on that video's own sound (the .kas is timed to it); 0 when there is none."""
    if os.environ.get("RACE_TRIM_START", "1") != "1":
        return 0.0
    clean = Path(a.clean_video) if getattr(a, "clean_video", "") else None
    if getattr(a, "from_clean", False):
        clean = Path(video)
    if not clean or not clean.exists() or Path(video).resolve() == clean.resolve():
        return 0.0                                     # no MV to make the opening card again from
    try:
        h = hashlib.sha1(f"{clean.name}|{clean.stat().st_size}".encode()).hexdigest()[:8]
        cw = HERE / "work" / f"{re.sub(r'[^A-Za-z0-9_-]+', '_', clean.stem)[:40]}_{h}"
        cw.mkdir(parents=True, exist_ok=True)
        separate(extract_audio(clean, cw, None), cw, a.device)
        t = song_start(cw, L)
        return float(t) if t else 0.0
    except Exception as ex:
        print(f"  (song-start check skipped: {ex})")
        return 0.0


def shift_kas_files(kas_path, outdir, stem, extra):
    """After a remake cut extra s more off the start: the .kas times (and its video length) move that much
    earlier, the 1/2 mp3 lose the same start. The old .kas is kept as <name>.kas.bak-<time>. With an output
    folder of its own (a test) the moved copies go there and the song's own files stay as they are."""
    kas_path, outdir = Path(kas_path), Path(outdir)
    ms = int(round(extra * 1000))
    raw = kas_path.read_bytes().decode("utf-8")              # line ends kept as they are
    m = re.search(r'"project_setting"\s*:\s*\{\s*"duration"\s*:\s*(\d+)', raw)
    txt = re.sub(r'("start_time"\s*:\s*)(\d+)', lambda g: g.group(1) + str(max(0, int(g.group(2)) - ms)), raw)
    if m:
        d0 = m.group(1)
        txt = re.sub(r'("duration"\s*:\s*)' + d0 + r'\b', lambda g: g.group(1) + str(max(1000, int(d0) - ms)), txt)
    dst = outdir / kas_path.name
    if dst.resolve() == kas_path.resolve():
        shutil.copy2(kas_path, kas_path.with_name(f"{kas_path.name}.bak-{time.strftime('%Y%m%d-%H%M%S')}"))
    dst.write_bytes(txt.encode("utf-8"))
    print(f"  {dst.name}: every time {extra:.2f} s earlier (old one kept as .bak)")
    for k, (_, fmt) in KAS_AUDIO.items():
        src = kas_path.parent / f"{stem} - {k}.mp3"
        if not src.exists():
            continue
        out = outdir / src.name
        tmp = out.with_name(out.stem + " new.mp3")
        try:
            r_ = subprocess.run([str(c) for c in [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-ss",
                                f"{extra:.4f}", "-i", src.resolve(), "-vn", "-c:a", "libmp3lame", *fmt, tmp]], env=ENV)
            if r_.returncode != 0:
                raise RuntimeError(f"ffmpeg exit code {r_.returncode}")
            os.replace(tmp, out)
            print(f"  {out.name}: first {extra:.2f} s cut off")
        except Exception as ex:
            print(f"  ⚠ {src.name} not cut ({ex}): its start no longer fits the .kas")


def write_video_ass(a, video, work, L):
    """The video's lyrics file (work/lyrics.ass) from screen lines L, in the team's look: fonts, colours,
    romaji / pinyin, countdown dots, opening card. Used for a new song and for a .kas the team edited."""
    W, H = ktv_canvas(*probe_size(video), a.max_height)
    # handbook look for the video too: Calibri / 方正细圆, size and place as in the .kas, colour by singer
    a.hb_group, _ph = kas_language(a.name or Path(video).stem, L)
    if not a.color:
        a.color = "#{:02X}{:02X}{:02X}".format(*KAS_VOICE_RGB.get(a.voice, KAS_VOICE_RGB["male"]))
    # the look 卡拉字幕精灵 shows for this .kas: the team's edited .kas, or the one Project Race writes
    ks = getattr(a, "kas_style", None)
    if ks and a.hb_group == "latin" and (ks.get("family") != KAS_STYLE["latin"]["font"] or ks.get("tracking")):
        # English / Malay lyrics: always Calibri, no letter spacing (the team's rule, Dec 2026) — also when
        # the song's .kas was written with the Chinese look
        ks = a.kas_style = dict(ks, family=KAS_STYLE["latin"]["font"], tracking=0.0)
    if not ks:
        tpl = HERE / "templates" / ("kas_template.kas" if a.hb_group == "latin" else "kas_template_pinyin.kas")
        ks = kas_style(tpl) if tpl.exists() else None
        if ks:
            cfg_ = KAS_STYLE[a.hb_group]
            ks.update(family=cfg_["font"], bold=False, size=float(cfg_["size"]), tracking=0.0,
                      row1=cfg_["row1"], row2=cfg_["row2"])
        a.kas_style = ks
    alltext = " ".join(l["text"] for l in L)
    spec_text = "".join(ch for ch in alltext if ks and ks.get("spec_family") and ks["spec_lo"] <= ord(ch) <= ks["spec_hi"]) \
        if os.environ.get("RACE_SPECIFIC") == "1" else ""
    main_text = "".join(ch for ch in alltext if ch not in spec_text) if spec_text else alltext
    main_file = None
    if ks and ks.get("family"):
        cand = font_file(ks["family"], ks.get("bold"))
        if cand:
            try:
                from fontTools.ttLib import TTFont
                cm_ = TTFont(str(cand), fontNumber=0, lazy=True).getBestCmap() or {}
                need_ = {ord(ch) for ch in main_text if not ch.isspace()
                         # English: Calibri for the letters; a stray 乐队 / かな is drawn by a font that has it
                         and (a.hb_group != "latin" or ord(ch) <= 0x2FF)}
                if not need_ or sum(x in cm_ for x in need_) / len(need_) >= 0.99:
                    main_file = cand
            except Exception:
                main_file = None
    fam, font = pick_font(work, main_file or lyric_font(a.hb_group, main_text or alltext))
    meas_ = Measure(font)
    a.spec_fam = None
    # (the .kas "specific" Arial range is NOT what 卡拉字幕精灵 shows: the team sees Calibri for English /
    # Malay, so every letter stays in the lyric font; RACE_SPECIFIC=1 turns the Arial range back on)
    if ks and ks.get("spec_family") and spec_text and os.environ.get("RACE_SPECIFIC") == "1":
        sp_file = font_file(ks["spec_family"])
        if sp_file:
            sfam, sfont = pick_font(work, sp_file)
            a.spec_fam = sfam
            meas_ = MixMeasure(Measure(font), Measure(sfont), ks["spec_lo"], ks["spec_hi"])
    if ks and ks.get("tracking"):
        if not isinstance(meas_, MixMeasure):
            meas_ = MixMeasure(meas_)
        meas_.track = ks["tracking"] * (ktv_canvas(*probe_size(video), a.max_height)[1] / 1080)
    for f_ in ["C:/Windows/Fonts/arial.ttf"] + [v[1] for v in CARD_FONTS.values()]:   # romaji + opening card
        if Path(f_).exists():
            (work / "fonts").mkdir(exist_ok=True)
            if not (work / "fonts" / Path(f_).name).exists():
                shutil.copy(f_, work / "fonts" / Path(f_).name)
    # pinyin / romaji go into the handbook-style video automatically (handbook 8.3 step 5)
    a.hb_phon = _ph
    a.line_voices = None
    if a.voice == "duet":                    # countdown dots: blue / red for whoever sings that line
        try:
            a.line_voices = line_voices(L, work)
        except Exception:
            a.line_voices = None
    (work / "lyrics.ass").write_text(build_ass(L, W, H, fam, meas_, a), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description="Project Race: make a karaoke video automatically from a music video and lyrics.")
    ap.add_argument("video")
    ap.add_argument("lyrics", help="Text file, one lyric line per row — or a .ass lyric file you edited, "
                                   "which is used exactly as it is")
    ap.add_argument("--title", default="")
    ap.add_argument("--artist", default="")
    ap.add_argument("--color", default="", help="Sung colour, e.g. #FF5FA2 (default: by singer — male blue, "
                                                 "female red, duet green, as in the handbook)")
    ap.add_argument("--size", type=float, default=1.0, help="Lyric size, 0.7–1.5")
    ap.add_argument("--position", choices=["bottom", "top"], default="bottom")
    ap.add_argument("--layout", choices=["stagger", "center"], default="stagger")
    ap.add_argument("--audio", choices=["tracks", "both", "ktv", "ktv-swap", "instrumental", "original"],
                    default="tracks",
                    help="tracks = Track 1 vocal (原唱) + Track 2 instrumental (伴奏); "
                         "both = Track 1 instrumental + Track 2 vocal; ktv = one track, LEFT instrumental / "
                         "RIGHT original singer (karaoke-system style); ktv-swap = the opposite sides")
    ap.add_argument("--offset", type=float, default=0.0,
                    help="Shift all lyrics in seconds (negative = earlier). Re-runs are quick.")
    ap.add_argument("--device", choices=["auto", "cpu", "mps", "cuda"], default="auto",
                    help="mps = Apple GPU, cuda = NVIDIA GPU on Windows; try if cpu is slow")
    ap.add_argument("--out", default=None, help="Output folder (default: next to the video)")
    ap.add_argument("--no-render", action="store_true", help="Only make the timing files")
    ap.add_argument("--voice", choices=["auto", "male", "female", "duet"], default="auto",
                    help="Lyric colour in the .kas (handbook): male = blue, female = red, duet = blue / red by "
                         "line; auto (default) = found out from the singers and the singing")
    ap.add_argument("--name", default="",
                    help="Name for the .kas / mp3 files (default: 'Singer - Song - Language' from the lyrics file)")
    ap.add_argument("--no-proofread", action="store_true",
                    help="Skip the spelling check of the lyrics")
    ap.add_argument("--listen-check", action="store_true",
                    help="Test: the AI also listens to the song and compares the words (unreliable on "
                         "mixed-language songs, adds a few minutes)")
    ap.add_argument("--keep-faint", action="store_true",
                    help="(default now) keep lyric lines even where the singing is only faint background voice")
    ap.add_argument("--composer", default="", help="Opening card: composer(s), e.g. \"BoA、Shaun Kim\"")
    ap.add_argument("--lyricist", default="", help="Opening card: lyricist(s)")
    ap.add_argument("--maker", default="",
                    help="Opening card 'Subtitling : CLD_<name>_<MMYY>': 1 = Xiao Qing, 2 = Xiao Jin, 3 = Xiao Tian, "
                         "or a name")
    ap.add_argument("--clean-video", default="",
                    help="Remake from a .kas: the song's \"(无字幕)\" video, used instead of the MV unless the opening card changed")
    ap.add_argument("--from-clean", action="store_true",
                    help="Remake from a .kas: the video given is Project Race's \"(无字幕)\" video (card, logo, cut start, "
                         "erased MV lyrics already in it): only the lyrics are put on it")
    ap.add_argument("--maker-default", default="",
                    help="Remake from a .kas: the maker used only when the earlier run's settings are not found")
    ap.add_argument("--no-card", action="store_true", help="No opening card (song / singer / credits)")
    ap.add_argument("--no-logo", action="store_true", help="No department logo")
    ap.add_argument("--drop-faint", action="store_true",
                    help="Leave out lyric lines where the singing is only faint background voice "
                         "(off by default: the team's finished .kas keep those lines)")
    ap.add_argument("--retime-listen", action="store_true",
                    help="Old re-timing by listening (off by default: the listening check during matching "
                         "replaced it and is more accurate)")
    ap.add_argument("--no-kas", action="store_true",
                    help="Don't make the KTV delivery files (<name>.kas + <name> - 1.mp3 / - 2.mp3)")
    ap.add_argument("--instrumental-file", default=None,
                    help="Official instrumental (伴奏) to use instead of the AI-separated music")
    ap.add_argument("--original-file", default=None,
                    help="Official original-singer audio (原唱) to use for the singer side")
    ap.add_argument("--audio-file", default=None,
                    help="Separate audio file, for videos that have no sound of their own")
    ap.add_argument("--max-height", type=int, default=0,
                    help="Shrink the output to this height, e.g. 1080 for KTV players (default: keep the source size)")
    ap.add_argument("--video-text", choices=["blur", "keep", "remove"], default=None,
                    help="The music video's own lyrics under our lines: blur them (default), keep them, or remove "
                         "them (erased by filling in from the picture around them; uses the graphics card, slower)")
    ap.add_argument("--cover-subs", action="store_true",
                    help="The music video has its own lyrics: they are always looked for, and erased where they sit under our lines")
    ap.add_argument("--pinyin", action="store_true",
                    help="Show Hanyu Pinyin (with tone marks) above Chinese characters")
    ap.add_argument("--keep-lines", action="store_true",
                    help="(default now) use the lyric rows exactly as written — one row = one screen line")
    ap.add_argument("--split-lines", action="store_true",
                    help="Re-break the lyric rows by the singing (old behaviour, for lyrics pasted as long rows). "
                         "Off by default: the team splits the lyrics into lines of at most 10 characters itself")
    ap.add_argument("--no-fix", action="store_true",
                    help="Don't fix the lyrics automatically (leave out unsung rows, fill missing parts)")
    ap.add_argument("--listen", action="store_true",
                    help="Test: listen to singing that has no lyrics and try to add what is missing")
    ap.add_argument("--language", default=None,
                    help="Language code for listening to missing lyrics, e.g. ms, en, ja, zh (default: from the folder name)")
    ap.add_argument("--max-line", type=float, default=None,
                    help="Longest screen line in Chinese characters (English letters count as half). "
                         "Default 14, or 8 for Chinese / Japanese / Korean lyrics")
    a = ap.parse_args()
    if a.device == "auto":
        a.device = best_device()
        if a.device != "cpu":
            print(f"  Using the graphics card ({a.device}) for the AI steps")
    a.max_line_auto = a.max_line is None
    if a.max_line is None:
        a.max_line = 14

    t0 = time.time()
    video = Path(a.video).expanduser()
    if not video.exists():
        sys.exit(f"✖ Video not found: {video}")
    lyr_path = Path(a.lyrics).expanduser()
    if not lyr_path.exists():
        sys.exit(f"✖ Lyrics file not found: {lyr_path}")
    if re.search(r" karaoke( 拼音)?( edited)?$", video.stem):
        sys.exit("✖ This is a karaoke video Project Race already made (it has lyrics on it).\n"
                 "  Drag in the ORIGINAL music video instead.")
    if lyr_path.suffix.lower() == ".ass":
        return render_edited_ass(a, video, lyr_path, t0)
    if lyr_path.suffix.lower() == ".kas":
        return render_from_kas(a, video, lyr_path, t0)
    if lyr_path.suffix.lower() == ".kax":
        sys.exit("✖ This is a 卡拉字幕精灵 project file (.kax), which Project Race cannot read.\n"
                 "  In 卡拉字幕精灵 save / export the lyrics as a .kas file and use that .kas instead.")
    lines = read_lyrics(lyr_path)
    if a.pinyin and any(KANA_RE.search(l) for l in lines):
        sys.exit("✖ Pinyin is for Chinese songs. These lyrics are Japanese, so run without the pinyin option.")
    title = a.title or ""
    stem = video.stem
    if not a.name:
        a.name = delivery_name(video, lyr_path, lines)
    # opening-card labels follow the song's language: from "Singer - Song - Language", else the lyrics
    _np = [p.strip() for p in re.split(r"\s+[-–]\s+", a.name or "")]
    a.card_lang = _np[-1] if len(_np) >= 3 else (lyrics_language_name(lines) or "")
    # 华语 lyrics in Simplified, 粤语 / 闽南语 lyrics in Traditional characters (the team's rule)
    lines, _conv = chinese_script(lines, f"{a.name} {_np[-1] if len(_np) >= 3 else ''} {lyr_path.stem}")
    if _conv:
        print(f"  Lyrics changed to {_conv}")
    global LRC_TIMES
    if LRC_TIMES and len(LRC_TIMES) == len(lines):
        LRC_TIMES = [(l, t) for l, (_, t) in zip(lines, LRC_TIMES)]   # the same rows, in the script now used
    # composer / lyricist settled now (asked in the window if not found), not after 10 minutes of work
    fill_credits(a, lyr_path)
    outdir = Path(a.out).expanduser() if a.out else song_folder(video, a.name)
    outdir.mkdir(parents=True, exist_ok=True)
    # saved AI work is keyed by the video file itself (name + size), not its folder,
    # so moving the song or the Project Race folder keeps it
    h = hashlib.sha1(f"{video.name}|{video.stat().st_size}".encode()).hexdigest()[:8]
    work = HERE / "work" / f"{re.sub(r'[^A-Za-z0-9_-]+', '_', stem)[:40]}_{h}"
    work.mkdir(parents=True, exist_ok=True)

    print(f"Song: {title or stem}   Lyric rows read: {len(lines)}")
    audio_file = Path(a.audio_file).expanduser() if a.audio_file else None
    if audio_file and not audio_file.exists():
        sys.exit(f"✖ Audio file not found: {audio_file}")
    audio = extract_audio(video, work, audio_file)
    vocals, inst = separate(audio, work, a.device)
    lang = a.language or song_language(f"{video.parent.name} {video.stem} {a.name} {lyr_path.stem}", lines)
    raw, al = align(lines, vocals, work, a.device, lang)
    fixes = []
    if not a.no_fix:
        lines, raw, fixes = auto_fix(lines, al, voice_activity(work), work, lang, a.max_line, a.listen)
    _ln = getattr(al, "lrc_notes", [])
    if len(_ln) >= 3 and len(_ln) >= 0.1 * max(1, len(lines)):
        # an LRC's times also set the ORDER of its rows: many wrong times = rows in the wrong order, which
        # no re-timing can undo (tested: DIIV with 6 rows' times moved 12 s: 86.6 % of words within 0.3 s
        # instead of 95.4 %)
        fixes.append(f"❌ THIS LRC DOES NOT FIT THIS VIDEO WELL: {len(_ln)} rows are sung at other times than the "
                     f"LRC says, so the order of the lines may be wrong too. Check the LRC against this video, or "
                     f"use a .txt of the lyrics as sung, and run again.")
    for t_lrc, txt, t_sung in sorted(_ln):
        # the LRC said one time, the singing says another: the singing wins, the team is told
        fixes.append(f"⚠ LRC time looks wrong: '{txt[:40]}' — the LRC says {mmss(t_lrc)}, but it is sung at "
                     f"{mmss(t_sung)} (kept where it is sung; check this line)")
    if getattr(al, "lrc_notes", None):
        print(f"  LRC check: {len(al.lrc_notes)} row(s) where the LRC time and the singing disagree — kept where sung")
    # an LRC timed word by word has every row written out where it is sung (repeats too): nothing is put in
    # (PINKPANTHERESS - STATESIDE: 28 "Ha ha / Mwah" rows put in at 2:38 from the listening AI's "ha ha"s — the
    # LRC has none there)
    if not a.no_fix and os.environ.get("RACE_FILL", "1") == "1" and not LRC_WORDS:
        try:                                      # a chorus written once but sung again: put in again there
            lines2, _added = fill_repeats(lines, raw, al)
            if _added:
                raw = al.rows(lines2)
                lines = lines2
                for t_, b_ in _added:
                    print(f"  Sung again but not in the lyrics: put in at {mmss(t_)}  {' / '.join(b_)[:60]}")
                    fixes.append(f"🔧 Put in again at {mmss(t_)}: '{' / '.join(b_)[:50]}' — sung there, but written "
                                 f"only once in the lyrics file")
        except Exception as ex:
            print(f"  (repeat check skipped: {ex})")
    try:
        raw = place_vocalise(raw, voice_activity(work))
    except Exception:
        pass
    if os.environ.get("RACE_PAREN", "1") == "1":
        try:                                      # words in ( ): kept only when they are really heard
            raw, _pk, _pd = paren_check(raw, al)
            if _pk or _pd:
                print(f"  Words in brackets: {len(_pk)} heard and kept, {len(_pd)} not heard and left out")
            for t_, txt, sc_, hf_ in _pd:
                fixes.append(f"🔧 Left out '{txt[:40]}' at {mmss(t_)} — in brackets and not heard in the song")
            if os.environ.get("RACE_PARENDBG") == "1":
                for t_, txt, sc_, hf_ in sorted(_pk + _pd):
                    print(f"   [paren] {t_:7.2f} {txt[:30]:30} score {sc_:.2f} heard {hf_:.2f}")
        except Exception as ex:
            print(f"  (bracket check skipped: {ex})")
    if os.environ.get("RACE_PULL", "1") == "1":
        try:                                      # rows dragged away from singing that has no lyrics on it
            raw, _moved = pull_into_gaps(raw, al, voice_activity(work))
            for t_old, t_new, txt in _moved:
                print(f"  Moved onto the singing: {mmss(t_old)} -> {mmss(t_new)}  {txt[:40]}")
                fixes.append(f"🔧 Moved '{txt[:40]}' from {mmss(t_old)} to {mmss(t_new)} (it was sung there, "
                             f"no lyrics were on that singing)")
        except Exception as ex:
            print(f"  (gap check skipped: {ex})")
    if os.environ.get("RACE_TORN", "0") == "1":           # (off: did not fix DERIK FEIN's torn line yet)
        try:                                      # one sung line torn over many seconds: matched again compactly
            raw, _torn = compact_torn(raw, al)
            for t_old, t_new, txt in _torn:
                print(f"  Line kept together: {txt[:40]} ({mmss(t_old)})")
        except Exception as ex:
            print(f"  (torn-line check skipped: {ex})")
    if os.environ.get("RACE_UNSQ", "1") == "1":
        try:                                      # words squeezed into a blink, spread over their singing
            raw = unsqueeze(raw, voice_activity(work))
        except Exception as ex:
            print(f"  (squeeze check skipped: {ex})")
    if os.environ.get("RACE_XCHECK", "1") == "1":
        try:
            n_chk = cross_check(raw, lines, vocals, work, a.device, al=al)
            a.n_check = n_chk
        except Exception as ex:
            print(f"  (second timing check skipped: {ex})")
    if os.environ.get("RACE_WALIGN", "1") == "1" and not a.no_fix:
        try:                                      # the listening AI's own alignment, where a chorus drifted
            raw, _so = second_opinion(raw, lines, work, lang, al)
            if _so:
                print(f"  Second opinion: {_so} row(s) moved to where the listening AI and the music put them")
        except Exception as ex:
            print(f"  (second-opinion check skipped: {ex})")
        if os.environ.get("RACE_STRETCH", "1") == "1":
            try:                                  # whole stretches where the listening AI heard the rows better
                raw, _st = stretch_opinion(raw, lines, work, lang, al)
                if _st:
                    print(f"  Stretch check: {_st} row(s) moved to where the listening AI heard them")
            except Exception as ex:
                print(f"  (stretch check skipped: {ex})")
    if os.environ.get("RACE_SNAP", "0") == "1":
        try:                                      # word-by-word check against where the voice starts
            raw = snap_onsets(raw, work)
        except Exception as ex:
            print(f"  (word onset check skipped: {ex})")
    try:                                          # which rows the listening AI heard where they are
        _ls = [r["text"] for r in raw]
        _sp = {k: (r["words"][0]["start"], r["words"][-1]["end"]) for k, r in enumerate(raw) if r["words"]}
        for k, r in enumerate(raw):
            r["heard"] = keep_row(_ls, k, _sp, al) and not VOCALISE_RE.match(r["text"] or "")
    except Exception:
        pass
    rows_aligned = raw
    # the team's own line breaks are kept exactly (one lyric row = one .kas row = one screen line);
    # re-breaking by the singing only when asked for (--split-lines)
    if a.split_lines and not a.keep_lines:
        max_line = a.max_line
        if a.max_line_auto and any(KANA_RE.search(l) or HAN_RE.search(l) or HANGUL_RE.search(l) for l in lines):
            # Chinese / Japanese / Korean: short screen lines split at the singer's breaths, as the team does
            # them (about 6-8 characters: 見えない未来 / が散らつく)
            max_line = 8
            if any(HANGUL_RE.search(l) for l in lines) and not any(KANA_RE.search(l) for l in lines):
                # Korean breaks only at spaces; the team's Korean lines are about 7, at most 11-12 long
                # (헤어지자 다신 보지 말자) — TXT - DREAMER, WONPIL - VOICELESS, COUPLE
                max_line = 11
        raw = regroup(raw, max_line)
    elif os.environ.get("RACE_SPLITROWS", "1") == "1":
        # the team's screen-line rules on any lyrics: capital letter mid-line = new line, English / Malay at
        # most 70 % of the screen wide, Chinese at most 10 characters (lines otherwise kept as written)
        try:
            n0 = len(raw)
            raw = split_rows(raw)
            if len(raw) != n0:
                print(f"  Long lines / capital letters: {len(raw) - n0} extra line break(s) made")
        except Exception as ex:
            print(f"  (line-length check skipped: {ex})")
    # each word starts TEAM_LEAD (0.13 s) before the AI hears it
    L = finish_timing(raw, a.offset - TEAM_LEAD)
    if os.environ.get("RACE_ROW_ENDS", "1") == "1":
        try:                                      # a row's last word ends with the voice (the team's .kas)
            L = row_last_ends(L, work, a.offset - TEAM_LEAD)
        except Exception as ex:
            print(f"  (row-end check skipped: {ex})")
    # OFF: on soft songs (keshi - MISS ME orchestral) quiet singing counted as silence and 49 words ended
    # 0.4-1.2 s too early, so the wipe ran ahead of the singing; word starts never depended on it
    if os.environ.get("RACE_VEND", "0") == "1":
        try:                                      # word ends where the voice stops
            L = voice_ends(L, work, a.offset - TEAM_LEAD)
        except Exception as ex:
            print(f"  (word-end check skipped: {ex})")
    retimed = []
    if a.retime_listen and not a.no_proofread:
        try:
            lang0 = a.language or song_language(f"{video.parent.name} {video.stem} {lyr_path.stem}", lines)
            L, retimed = retime_by_listening(L, work, lang0)
            for r_ in retimed:
                print("  " + r_)
        except Exception as ex:
            print(f"  (re-timing by listening skipped: {ex})")
    L = strip_punct(L)
    if os.environ.get("RACE_LRC_WORDS", "1") == "1":
        try:
            L, _ = lrc_word_fix(L, heard=heard_words(work))
        except Exception as ex:
            print(f"  (LRC word times skipped: {ex})")
    faint = []
    if a.drop_faint and not a.keep_faint:
        L, faint = drop_faint_lines(L, work)
        if faint:
            print(f"  Left out {len(faint)} line(s) where the singing is only faint background voice")
    if os.environ.get("RACE_EASE", "1") == "1":
        try:
            L = ease_short_lines(L)
        except Exception as ex:
            print(f"  (short-line check skipped: {ex})")

    cr_ = read_credits(lyr_path)
    a.composer = a.composer or cr_.get("composer", "")
    a.lyricist = a.lyricist or cr_.get("lyricist", "")
    a.title = title
    # who sings (man / woman / duet, each duet line coloured) — unless chosen by hand
    if a.voice == "auto":
        try:
            v_ = resolve_voice(a, L, work)
            print(f"  Singer: {v_} ({'blue' if v_ == 'male' else 'red' if v_ == 'female' else 'duet: blue / red by line'})"
                  + (f"  — {a.voice_how}" if getattr(a, "voice_how", "") else ""))
        except Exception as ex:
            a.voice = "male"
            print(f"  (singer check skipped: {ex})")
    # rude words shown as f*** / s*** / f**king (only on screen and in the .kas; the AI timed the real words)
    if os.environ.get("RACE_CENSOR", "1") == "1":
        L, n_rude = censor_lines(L)
        if n_rude:
            print(f"  Rude words hidden with *: {n_rude}")
    # the start and the end of the music video that are not the song (Studio, Dec 2026: the start too)
    a.trim_start, a.trim_end = None, None
    if os.environ.get("RACE_TRIM", "1") == "1":
        try:                                      # the music video's outro after the song is cut off
            a.trim_end = song_end(work, L)
            if a.trim_end:
                print(f"  The song is over at {mmss(a.trim_end)}: the rest of the music video (credits / outro) "
                      f"is cut off")
        except Exception as ex:
            print(f"  (song-end check skipped: {ex})")
    L_audio = L                                   # the music video's own times, for the checks that listen
    if os.environ.get("RACE_TRIM_START", "1") == "1":
        try:                                      # a scene / talking / silence before the song is cut off
            a.trim_start = song_start(work, L)
            if a.trim_start:
                print(f"  The song starts at {mmss(a.trim_start)}: what comes before it (scene, talking, silence) "
                      f"is cut off; the song's own intro stays")
                fixes.append(f"✂ Cut off the first {a.trim_start:.1f} s of the music video (no song music there: a "
                             f"scene, talking or silence). All times below are in the new, shorter video.")
                L = shift_lines(L, -a.trim_start)
                if a.trim_end:
                    a.trim_end = round(a.trim_end - a.trim_start, 2)
        except Exception as ex:
            print(f"  (song-start check skipped: {ex})")
    T_cut = a.trim_start or 0.0
    if os.environ.get("RACE_HELDFIT", "1") == "1":
        try:                                      # gembi-raaaa: the start on time, the held "ra" not drawn out
            L, _nh = fit_held_ends(L)
            if _nh:
                print(f"  Long notes at the end of {_nh} word(s): those words end sooner, so the start of each "
                      f"word is wiped on time")
        except Exception as ex:
            print(f"  (long-note check skipped: {ex})")
    write_video_ass(a, video, work, L)

    base = outdir / (f"{stem} karaoke 拼音" if a.pinyin else f"{stem} karaoke")
    # Named so it does NOT contain the video's name: players like VLC auto-load any subtitle file
    # whose name contains the video's name and draw it over the burned-in lyrics (a second, messy layer).
    # the song folder holds only what the team uses (karaoke MV, (无字幕) MV, .kas, - 1 / - 2 .mp3); the
    # check file, timing project and .ass go to the song's work folder (RACE_EXTRAS=1: next to them again)
    xdir = outdir if os.environ.get("RACE_EXTRAS", "0") == "1" else work / "extra"
    xdir.mkdir(parents=True, exist_ok=True)
    xbase = xdir / Path(base).name
    shutil.copy(work / "lyrics.ass", xdir / (f"{stem} 歌词 拼音.ass" if a.pinyin else f"{stem} 歌词.ass"))
    if fixes:
        Path(f"{xbase} lyrics used.txt").write_text(
            "# The lyrics as used in this video, after Project Race fixed them (see the check file)\n"
            + "\n".join(r["text"] for r in rows_aligned) + "\n", encoding="utf-8")
    proj = {"app": "karaoke-maker", "version": 1, "lyrics": "\n".join(l["text"] for l in L),
            "title": title, "artist": a.artist, "color": a.color.upper(), "size": a.size,
            "pos": a.position, "layout": a.layout, "pinyin": bool(a.pinyin),
            "lines": [{"text": l["text"], "start": round(l["start"], 2), "end": round(l["end"], 2),
                       "words": [{"text": w["text"], "start": round(w["start"], 2), "end": round(w["end"], 2),
                                  **({"check": True} if w.get("check") else {})}
                                 for w in l["words"]]} for l in L]}
    # everything needed to make the video again from a .kas the team edited (drag the .kas in)
    proj["remake"] = {k: getattr(a, k, None) for k in RAW_REMAKE_KEYS}
    proj["remake"]["video"] = str(Path(video).resolve())
    proj["remake"]["outdir"] = str(Path(outdir).resolve())
    proj["remake"]["logo"] = logo_id() if not getattr(a, "no_logo", False) else ""
    proj["remake"]["card_date"] = card_date()             # the month on its card (a remake later redraws it)
    Path(f"{xbase} project.json").write_text(json.dumps(proj, ensure_ascii=False, indent=1), encoding="utf-8")
    # also kept with the video's saved AI work, so an edited .kas found anywhere, under any name, finds it —
    # only by a real run (one that makes the video), never by a timing-only or test run
    if not a.no_render and not a.out:
        (work / "remake.json").write_text(json.dumps(proj["remake"], ensure_ascii=False, indent=1), encoding="utf-8")

    if not a.no_kas:
        write_ktv_files(a, L, video, audio, inst, outdir, a.name or delivery_name(video, lyr_path))
    # also the video WITHOUT lyrics (card + logo + 1920x1080, bars blurred): the team puts their corrected
    # .kas on it in 卡拉字幕精灵 themselves — no second run of Project Race needed
    clean_out = None
    if not a.no_render and os.environ.get("RACE_CLEAN", "1") == "1":
        clean_out = Path(outdir) / f"{a.name or delivery_name(video, lyr_path)} (无字幕).mp4"
    if not a.no_render:
        render_with_audio(a, video, work, audio, inst, f"{base}.mp4", clean_out=clean_out)

    print(f"\n✔ Done in {(time.time() - t0) / 60:.1f} min")
    if not a.no_render:
        print(f"  Video:   {base}.mp4")
        if clean_out:
            print(f"  Without lyrics (card + logo, for your own .kas): {clean_out}")
    print(f"  Timing:  {xbase} project.json")
    try:
        # (offset: where the shorter video's times are in the music video's sound)
        rep = lyrics_check(rows_aligned, L, work, a.offset - T_cut)
    except Exception as ex:
        rep = [f"(Lyrics check could not run: {ex})"]
    # (notes written before the start was cut: their times moved into the shorter video; the ✂ note has none)
    rep = shift_report_times(fixes, T_cut) + shift_report_times(retimed, T_cut) + rep
    # words the two independent timings (and the listening AI) disagree on: look at these first
    chk = [(w["start"], w["text"].strip(), l["text"]) for l in L for w in l["words"] if w.get("check")]
    if chk:
        rep.append(f"👀 CHECK THESE {len(chk)} WORD(S) FIRST — the two timings disagree there "
                   f"(about half of all timing mistakes are among them; the rest of the song agreed):")
        # (whole seconds cut, not rounded: 42.79 s is 0:42.7, not 0:43.7)
        rep += [f"   {int(t // 60)}:{int(t % 60):02d}.{int(t % 1 * 10)}  {wd:14}  in: {lt[:40]}" for t, wd, lt in chk[:60]]
        if len(chk) > 60:
            rep.append(f"   … and {len(chk) - 60} more")
    if not a.no_proofread:
        try:
            rep = shift_report_times(language_check(L_audio, work), T_cut) + rep
        except Exception as ex:
            rep.append(f"(Language check could not run: {ex})")
        try:
            rep += spell_check(lines, lyr_path)
        except Exception as ex:
            rep.append(f"(Spelling check could not run: {ex})")
    if a.listen_check:              # experimental: the listening AI mishears mixed-language singing
        try:
            lang_ = a.language or song_language(f"{video.parent.name} {video.stem} {lyr_path.stem}", lines)
            rep += shift_report_times(proofread(L_audio, hear_song(work, lang_)), T_cut)
        except Exception as ex:
            rep.append(f"(Lyrics check by listening could not run: {ex})")
    if faint:
        rep.append(f"✂ LEFT OUT {len(faint)} LINE(S): the singing there is only faint background voice "
                   "(not clear enough to sing along). Listen once to check:")
        rep += shift_report_times([f"   at {mmss(l['start'])} ({l['rel_db']:+.0f} dB)  {l['text'][:45]}" for l in faint], T_cut)
    weak =[(i + 1, l) for i, l in enumerate(L) if l["score"] < 0.25]
    if weak:
        rep.append("Lines where the singing was harder to match (worth a look):")
        rep += [f"   line {n:>3} at {mmss(l['start'])}  {l['text'][:40]}" for n, l in weak[:15]]
    print("\n" + "=" * 70 + "\nLYRICS CHECK\n" + "-" * 70)
    print("\n".join(rep))
    print("=" * 70)
    Path(f"{xbase} check.txt").write_text("LYRICS CHECK\n" + "\n".join(rep) + "\n", encoding="utf-8")
    print(f"  (Saved as: {xbase} check.txt)")
    print(f"CHECK FILE: {xbase} check.txt")                # for the app / batch
    print("\n  Lyrics a little early or late overall? Re-run with --offset 0.2 (or -0.2). It only re-renders.")


if __name__ == "__main__":
    main()
