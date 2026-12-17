"""Score race.py .kas output against the team's hand-timed .kas.

usage: python score.py <maker dir (for race.kas_to_lines)> <ref.kas> <hyp.kas> [cut seconds]
(cut seconds: what race.py cut off the start of the video; its .kas times are on the shorter video)
Prints one JSON object: lines (ref rows), line_ok (start within 0.3 s), line_ok5 (0.5 s), med_err,
words (ref tokens), words_kept (exact LCS), word_ok (matched token starts within 0.3 s).
Tokens: one per CJK/kana/hangul/thai character, one per Latin word.
"""
import json, re, sys, unicodedata
from difflib import SequenceMatcher

sys.path.insert(0, sys.argv[1])
import race  # noqa: E402

try:                                    # compare Traditional and Simplified as the same characters
    from opencc import OpenCC
    _T2S = OpenCC("t2s").convert
except Exception:
    _T2S = lambda x: x

CJK = re.compile(r"[぀-ヿ㐀-鿿가-힯฀-๿豈-﫿]")


def tokens(lines):
    """[(token, start of the word it belongs to)] in sung order."""
    out = []
    for ln in lines:
        for w in ln["words"]:
            t = _T2S(unicodedata.normalize("NFKC", w["text"]).lower())
            buf = ""
            for ch in t:
                if CJK.match(ch):
                    if buf:
                        out.append((buf, w["start"])); buf = ""
                    out.append((ch, w["start"]))
                elif ch.isalnum() or ch == "'":
                    buf += ch
                else:
                    if buf:
                        out.append((buf, w["start"])); buf = ""
            if buf:
                out.append((buf, w["start"]))
    return out


def lcs_pairs(a, b):
    """Index pairs of one longest common subsequence of token texts (exact DP, not difflib's heuristic)."""
    n, m = len(a), len(b)
    prev = [0] * (m + 1)
    rows = []
    for i in range(1, n + 1):
        cur = [0] * (m + 1)
        ai = a[i - 1]
        for j in range(1, m + 1):
            cur[j] = prev[j - 1] + 1 if ai == b[j - 1] else (prev[j] if prev[j] >= cur[j - 1] else cur[j - 1])
        rows.append(cur)
        prev = cur
    pairs, i, j = [], n, m
    while i > 0 and j > 0:
        if a[i - 1] == b[j - 1]:
            pairs.append((i - 1, j - 1)); i -= 1; j -= 1
        elif (rows[i - 2][j] if i > 1 else 0) >= rows[i - 1][j - 1]:
            i -= 1
        else:
            j -= 1
    return pairs[::-1]


def norm(s):
    return "".join(ch for ch in _T2S(unicodedata.normalize("NFKC", s).lower()) if ch.isalnum())


def match_lines(ref, hyp):
    """Each ref line -> the hyp line with the most similar text near its place (in order)."""
    out, j0 = [], 0
    hn = [norm(h["text"]) for h in hyp]
    for r in ref:
        rn = norm(r["text"])
        best, bj = 0.0, None
        for j in range(j0, min(len(hyp), j0 + 12)):
            sc = SequenceMatcher(None, rn, hn[j], autojunk=False).ratio()
            if sc > best:
                best, bj = sc, j
        if bj is not None and best >= 0.6:
            out.append((r, hyp[bj]))
            j0 = bj + 1
        else:
            out.append((r, None))
    return out


def main():
    ref = race.kas_to_lines(sys.argv[2])
    hyp = race.kas_to_lines(sys.argv[3])
    cut = float(sys.argv[4]) if len(sys.argv) > 4 else 0.0
    for ln in hyp:
        ln["start"] += cut; ln["end"] += cut
        for w in ln["words"]:
            w["start"] += cut; w["end"] += cut
    pairs = match_lines(ref, hyp)
    errs = [abs(r["start"] - h["start"]) for r, h in pairs if h is not None]
    rt, ht = tokens(ref), tokens(hyp)
    lp = lcs_pairs([t for t, _ in rt], [t for t, _ in ht])
    wok = sum(1 for i, j in lp if abs(rt[i][1] - ht[j][1]) <= 0.3)
    errs.sort()
    res = {"lines": len(ref), "hyp_lines": len(hyp), "matched": len(errs),
           "line_ok": sum(e <= 0.3 for e in errs), "line_ok5": sum(e <= 0.5 for e in errs),
           "med_err": round(errs[len(errs) // 2], 3) if errs else None,
           "words": len(rt), "words_kept": len(lp), "word_ok": wok}
    print(json.dumps(res))


if __name__ == "__main__":
    main()
