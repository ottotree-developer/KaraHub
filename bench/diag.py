"""Line by line: where race.py's timing differs from the team's .kas (for finding what to fix).

usage: python diag.py <maker dir> <bench dir> <model> [id ...]
Reads <bench>/results.jsonl (for the cut) and <bench>/out/<model>/<id>/*.kas. Prints, per song, every team line
with race.py's start minus the team's (+ = late), marking lines off by more than 0.3 s, then a summary
of the signed errors (a whole song early or late shows as a shifted median).
"""
import json, sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
sys.path.insert(0, str(Path(__file__).resolve().parent))
import race  # noqa: E402
from score import match_lines  # noqa: E402

bench, model = Path(sys.argv[2]), sys.argv[3]
want = set(sys.argv[4:])
cuts = {}
for line in (bench / "results.jsonl").read_text(encoding="utf-8-sig").splitlines():
    if line.strip():
        r = json.loads(line)
        if r["model"] == model:
            cuts[r["id"]] = float(r.get("cut") or 0)
for sid in sorted(cuts):
    if want and sid not in want:
        continue
    hyp_k = next((bench / "out" / model / sid).glob("*.kas"), None)
    if not hyp_k:
        print(f"== {sid}: no .kas"); continue
    ref = race.kas_to_lines(bench / "songs" / f"{sid}.kas")
    hyp = race.kas_to_lines(hyp_k)
    for ln in hyp:
        ln["start"] += cuts[sid]
    pairs = match_lines(ref, hyp)
    errs = [h["start"] - r["start"] for r, h in pairs if h]
    bad = [e for e in errs if abs(e) > 0.3]
    s = sorted(errs)
    print(f"== {sid}: {len(ref)} lines, {len(errs)} matched, {len(errs) - len(bad)} within 0.3 s "
          f"({100 * (len(errs) - len(bad)) / max(1, len(ref)):.1f}%), median {s[len(s) // 2] if s else 0:+.2f} s, "
          f"late>0.3: {sum(e > 0.3 for e in errs)}, early<-0.3: {sum(e < -0.3 for e in errs)}, unmatched: {len(ref) - len(errs)}")
    for r, h in pairs:
        if h is None:
            print(f"   {r['start']:7.2f}   ------   MISSING  {r['text'][:60]}")
        else:
            e = h["start"] - r["start"]
            mark = "  <<" if abs(e) > 0.3 else ""
            print(f"   {r['start']:7.2f} {h['start']:7.2f} {e:+6.2f}{mark}  {r['text'][:50]} | {h['text'][:40]}")
