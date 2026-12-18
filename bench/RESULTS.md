# Listening-model comparison (2026-12-18)

Which Whisper model should the video maker listen with (`RACE_LISTENER`)? Tested on the new PC
(AMD Ryzen 9 9900X3D, 32 GB, **NVIDIA RTX 5070 Ti 16 GB**) with KaraHub `aba1567`.

**Answer: keep `medium` (the default).** It times the most lines right, is as fast as `turbo`, and the larger
models are not better at timing — `large-v3` is worse and a third slower. The faster PC helps through speed
(about **30 s a song** for the whole timing on the graphics card), not through a bigger model.

## How

- 14 songs, 2 per language, from the team's own finished videos with the team's hand-timed `.kas`
  (the ground truth): en, ja, ko, ms, zh (Mandarin), yue (Cantonese), nan (Hokkien).
- Each song: `race.py <video> <lyrics.txt> --no-render`, the lyrics taken from the team's `.kas` (so the test is
  the timing, with the right words), once per model. Each model from its own copy of `engine\maker`.
- Scored by `score.py` against the team's `.kas`: line starts within 0.3 s (the agreed target: 95 %) and 0.5 s,
  words kept (exact LCS; Traditional and Simplified characters counted as the same), word starts within 0.3 s.
  race.py's cut-off video start is added back. Raw rows: `results-2026-12-18.jsonl`.

| model | songs | lines ≤0.3 s | lines ≤0.5 s | median song line error | words kept | words ≤0.3 s | time / song |
|---|---|---|---|---|---|---|---|
| medium | 14 | 91.4% | 94.4% | 0.07 s | 99.0% | 92.1% | 32 s |
| turbo | 14 | 89.2% | 92.3% | 0.07 s | 99.6% | 92.7% | 32 s |
| large-v3 | 14 | 86.1% | 90.6% | 0.08 s | 99.8% | 89.8% | 43 s |

Lines within 0.3 s, by language:

| language | medium | turbo | large-v3 |
|---|---|---|---|
| en | 91.8% | 91.3% | 85.2% |
| ja | 90.1% | 73.8% | 74.4% |
| ko | 81.1% | 84.6% | 83.3% |
| ms | 94.9% | 94.2% | 93.4% |
| zh | 100.0% | 96.4% | 96.4% |
| yue | 97.4% | 96.7% | 93.4% |
| nan | 92.0% | 94.2% | 82.6% |

Per song (lines ≤0.3 s / words kept / seconds):

| song | medium | turbo | large-v3 |
|---|---|---|---|
| en-1 | 91.8% / 100.0% / 32 | 88.5% / 98.9% / 40 | 82.8% / 100.0% / 42 |
| en-2 | 91.9% / 100.0% / 29 | 95.9% / 100.0% / 29 | 89.2% / 100.0% / 39 |
| ja-1 | 97.2% / 100.0% / 34 | 98.2% / 100.0% / 33 | 98.2% / 100.0% / 47 |
| ja-2 | 77.8% / 98.0% / 34 | 31.7% / 96.8% / 33 | 33.3% / 98.6% / 44 |
| ko-1 | 88.2% / 100.0% / 46 | 87.4% / 100.0% / 46 | 88.2% / 100.0% / 57 |
| ko-2 | 72.0% / 90.5% / 32 | 81.0% / 99.3% / 31 | 77.0% / 99.3% / 42 |
| ms-1 | 92.4% / 100.0% / 28 | 89.4% / 100.0% / 27 | 90.9% / 100.0% / 36 |
| ms-2 | 97.2% / 100.0% / 31 | 98.6% / 100.0% / 30 | 95.8% / 100.0% / 38 |
| zh-1 | 100.0% / 100.0% / 31 | 94.6% / 100.0% / 31 | 96.4% / 100.0% / 43 |
| zh-2 | 100.0% / 100.0% / 29 | 98.2% / 100.0% / 28 | 96.4% / 100.0% / 41 |
| yue-1 | 97.6% / 100.0% / 34 | 100.0% / 100.0% / 34 | 98.8% / 100.0% / 45 |
| yue-2 | 97.1% / 100.0% / 29 | 92.8% / 100.0% / 31 | 87.0% / 100.0% / 40 |
| nan-1 | 92.9% / 99.8% / 32 | 96.0% / 99.8% / 31 | 79.8% / 99.8% / 48 |
| nan-2 | 89.7% / 100.0% / 30 | 89.7% / 100.0% / 30 | 89.7% / 100.0% / 40 |

## Second run (same day, after installing the editor engine and the one-click installer)

Same 14 songs and models, from a fresh copy, with KaraHub `4b78059` (raw rows: `results-2026-12-18-run2.jsonl`).
The order is the same: **`medium` is still best.**

| model | lines ≤0.3 s | lines ≤0.5 s | words kept | words ≤0.3 s | time / song* |
|---|---|---|---|---|---|
| medium | 91.9% | 94.7% | 99.8% | 92.3% | 32 s |
| turbo | 89.6% | 92.8% | 99.7% | 90.9% | 32 s |
| large-v3 | 87.8% | 91.9% | 99.8% | 89.5% | 43 s |

\* without the first song, which also downloaded the model (6-12 min).

By language (medium / turbo / large-v3): en 91.3 / 88.3 / 83.2, ja 90.1 / 91.9 / 89.5, ko 84.1 / 74.4 / 82.4,
ms 94.9 / 94.9 / 92.0, zh 99.1 / 97.3 / 97.3, yue 98.0 / 96.1 / 94.1, nan 92.0 / 94.9 / 82.6.

The larger models vary from run to run: `ja-2` went from 32 % to 78-79 % for `turbo` / `large-v3`, and `ko-2` with
`turbo` from 81 % to 62 %. `medium` stayed within about a point per song, another reason to keep it.

## What else the test found (fixed before these numbers)

- **The RTX 5070 Ti could not be used at all**: PyTorch 2.5.1 (CUDA 12.1) has no code for RTX 50 cards, said the
  card was available, then every song failed ("no kernel image is available"). `setup.ps1` now installs PyTorch 2.7.1
  for CUDA 12.8 on those cards, and `race.py` falls back to the processor when a card does not work (`4e5305a`).
- **Whisper never listened** where `ffmpeg` is not on the PATH (every "second listening" step was skipped with
  `[WinError 2]`), which is also why a first run showed no difference between the models (`aba1567`).
- **Cantonese / Hokkien lyrics come out in Traditional characters** (临界疯癫 → 臨界瘋癲) while the team writes
  them in Simplified: a quarter of those songs' words differ from the team's .kas. Not changed — say which the
  team wants.

## Left to look at

- `ja-2` (TWS - SODA SODA) stays at 76-79 % for every model in the second run (the first run's 32 % for the
  larger models did not come back): the weakest song with `ko-2`.
- Korean `ko-2` (BIGBANG - BIIIG, 62-81 %) and Hokkien `nan-2` (87-95 %) are the other weak songs.
- Still short of the 95 % target: about 92 % of lines with `medium`; Korean and Japanese hold it back.

## Run it again

```
python bench\lyrics.py engine\maker D:\KaraBench\songs
powershell -ExecutionPolicy Bypass -File bench\bench.ps1 -Bench D:\KaraBench -Model medium
powershell -ExecutionPolicy Bypass -File bench\bench.ps1 -Bench D:\KaraBench -Model turbo
python bench\summarize.py D:\KaraBench\results.jsonl
```
