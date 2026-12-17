"""Team .kas -> <id>.txt (one sung row per line) for every song in the folder.

usage: python bench\lyrics.py engine\maker <Bench>\songs
"""
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import race
for k in sorted(Path(sys.argv[2]).glob("*.kas")):
    L = race.kas_to_lines(k)
    k.with_suffix(".txt").write_text("\n".join(l["text"] for l in L) + "\n", encoding="utf-8")
    print(k.stem, len(L), "lines")
