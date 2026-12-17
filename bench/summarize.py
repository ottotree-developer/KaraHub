"""results.jsonl -> per-model and per-language tables (markdown)."""
import json, sys
from collections import defaultdict

rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8-sig") if l.strip()]
models = list(dict.fromkeys(r["model"] for r in rows))
langs = ["en", "ja", "ko", "ms", "zh", "yue", "nan"]


def agg(rs):
    s = defaultdict(float)
    for r in rs:
        for k, v in r["score"].items():
            if isinstance(v, (int, float)) and k != "med_err":
                s[k] += v
        s["secs"] += r["secs"]
    meds = sorted(r["score"]["med_err"] for r in rs if r["score"].get("med_err") is not None)
    return s, (meds[len(meds) // 2] if meds else None)


def pct(a, b):
    return f"{100 * a / b:.1f}%" if b else "-"


print("| model | songs | lines ≤0.3 s | lines ≤0.5 s | median song line error | words kept | words ≤0.3 s | time / song |")
print("|---|---|---|---|---|---|---|---|")
for m in models:
    rs = [r for r in rows if r["model"] == m and "lines" in r["score"]]
    s, med = agg(rs)
    print(f"| {m} | {len(rs)} | {pct(s['line_ok'], s['lines'])} | {pct(s['line_ok5'], s['lines'])} | "
          f"{med:.2f} s | {pct(s['words_kept'], s['words'])} | {pct(s['word_ok'], s['words'])} | "
          f"{s['secs'] / max(1, len(rs)):.0f} s |")
print()
print("Lines within 0.3 s, by language:")
print()
print("| language | " + " | ".join(models) + " |")
print("|---|" + "---|" * len(models))
for lg in langs:
    cells = []
    for m in models:
        rs = [r for r in rows if r["model"] == m and r["id"].split("-")[0] == lg and "lines" in r["score"]]
        s, _ = agg(rs)
        cells.append(pct(s["line_ok"], s["lines"]))
    print(f"| {lg} | " + " | ".join(cells) + " |")
print()
print("Per song (lines ≤0.3 s / words kept / seconds):")
print()
print("| song | " + " | ".join(models) + " |")
print("|---|" + "---|" * len(models))
for sid in sorted({r["id"] for r in rows}, key=lambda x: (langs.index(x.split("-")[0]), x)):
    cells = []
    for m in models:
        r = next((r for r in rows if r["model"] == m and r["id"] == sid), None)
        if not r or "lines" not in r["score"]:
            cells.append("failed" if r else "-")
        else:
            sc = r["score"]
            cells.append(f"{pct(sc['line_ok'], sc['lines'])} / {pct(sc['words_kept'], sc['words'])} / {r['secs']}")
    print(f"| {sid} | " + " | ".join(cells) + " |")
