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

## All 35 team songs (5 per language), and what was fixed (2026-12-18, evening)

Every song of the team's references (`results-2026-12-18-35songs.jsonl` = the baseline), `medium`, lines within
0.3 s. `bench\diag.py` lists each team line against race.py's; most misses were a repeated chorus timed 1-10 s
off as a block.

| language | baseline | now (`48a43fc`) | songs still under 90 % |
|---|---|---|---|
| en | 92.3 % | **96.2 %** | — |
| yue | 93.3 % | **98.3 %** | — |
| zh | 89.4 % | **95.3 %** | — |
| nan | 92.7 % | **93.0 %** | — |
| ms | 92.6 % | **92.6 %** | ms-1 (78.8) |
| ja | 84.9 % | 87.7 % | ja-2 (76.2), ja-3 (68.8) |
| ko | 77.8 % | 81.2 % | ko-1 (89.8), ko-2 (83.0), ko-3 (84.8), ko-4 (77.6), ko-5 (71.9) |
| **all** | **88.3 %** | **91.4 %** | |

Fixed:
- `b33d581` A Chinese song with a few Japanese words (麗英 - 蝴蝶与花园: 爱されたい) was read entirely the
  Japanese way: 83 characters went missing from the .kas and rows drifted (yue-5 79.1 → 96.7 %).
- `f96b600` Repeated choruses: a row the listening AI heard in one copy gets an anchor in the other copies where
  the same music comes again (log-mel match of the vocals), and the listening AI's own alignment (stable-ts) is a
  second opinion where it disagrees with the timing AI on a row whose other copy both agree on. Not for Malay
  (the listening AI's Malay is too unsure).
- `48a43fc` Rows of one repeated sound ("La la la", "big big big") are no longer listening anchors: they tied
  the La-la rows of zh-5 to la-las 12-24 s later (zh-5 61.5 → 90.8 %).

Tried and not kept: snapping row starts to the voice onset (worse in every setting); Whisper `large-v3` as the
listening AI (ko 79.3, ja 85.6 — worse than `medium`); limiting how far a heard word may be matched (no change);
switching the repair steps off one by one (only the listening anchors matter much: without them ko 63 %).

## Second round (2026-12-19)

Same 35 songs. Japanese and Korean measured on their own runs with the final settings, the rest on the full run.

| language | baseline | 12-18 (`48a43fc`) | now | songs still under 90 % |
|---|---|---|---|---|
| en | 92.3 % | 96.2 % | **96.0 %** | — |
| yue | 93.3 % | 98.3 % | **97.8 %** | — |
| zh | 89.4 % | 95.3 % | **96.0 %** | — |
| nan | 92.7 % | 93.0 % | **95.2 %** | — |
| ms | 92.6 % | 92.6 % | **95.2 %** | — |
| ja | 84.9 % | 87.7 % | **90.3 %** | ja-2 (77.8), ja-3 (75.0) |
| ko | 77.8 % | 81.2 % | **85.2 %** | ko-3 (79.7), ko-4 (80.6), ko-5 (83.6), ko-2 (89.0) |
| **all** | **88.3 %** | **91.4 %** | **93.1 %** | |

Fixed:
- `08a801a` Each word's wipe now starts 0.13 s before its sound (was 0.05 s, from one fixed song): in all 35 team
  .kas every word, first or not, came a median 0.08 s late in every language but Cantonese. Lines within 0.3 s
  91.4 → 92.2 % on its own (ms-1 78.8 → 92.4 %).
- `08a801a` The listening AI sometimes loops ("di la di la …" ×200) and then hears nothing for 30+ s (9 of the
  35 songs). Such a song is heard again with the temperature fallback on the repetitive windows only, and loop
  words are not anchors (zh-5 90.8 → 95.4 %).
- `08a801a` Sung "n" ("kiss n tell") matches Whisper's "and".
- English inside Korean songs is matched by how it is sung (the same rules as English songs); inside Japanese
  and Chinese songs only by the common-word list. Most rows of the K-pop songs are English (365 of 532) and they
  were the weak ones: Korean 81.4 → 85.2 % (ko-5 71 → 84, ko-2 83 → 89). The rules on Japanese songs cost
  aespa KISS N TELL's chant (75 → 58 %), hence the word list only there.

Tried and not kept: listening a second time in English for the English rows of K-pop / J-pop (Whisper in English
over Korean singing heard lyric words in the wrong places: ko-1 −8, ko-5 −5 points); a Korean speech model for
the timing (`kresnik/wav2vec2-large-xlsr-korean`: on K-pop it placed 6 of 30 Korean rows right where race.py
had 28); moving rows that end up more than 1 s from where the listening AI heard them (they were few, no gain).
Best-of-two (race.py or the listening AI's own alignment, whichever is right) would only reach ko ~89 / ja ~91 %,
so mixing those two cannot bring Korean to 95 %.

## Third round (2026-12-19, `79fe75b`)

Same 35 songs, all run again with the new race.py.

| language | round 2 | now |
|---|---|---|
| en | 96.0 % | **96.4 %** |
| yue | 97.8 % | **97.8 %** |
| nan | 95.2 % | **97.1 %** |
| zh | 96.0 % | **96.0 %** |
| ms | 95.2 % | **95.4 %** |
| ja | 90.3 % | **90.8 %** |
| ko | 85.2 % | **87.4 %** |
| **all** | **93.1 %** | **94.0 %** |

Fixed:
- What the listening AI heard is compared by sound: Korean syllables by consonant class + vowel (끼리 heard 끼니,
  시선 heard 지선), English in songs that are not English by its consonant outline ("baddie" heard "body",
  "Blessed" heard "Blast"); English songs keep exact words (outline matching cost them 2 rows).
- A row is a listening anchor when half of it was heard (was 60 %): KIIIKIII "우리끼리 또 Crazy" heard as
  "우리 끼니 또 crazy" had stayed unanchored and 6 rows came out scrambled.
- Whisper writes "kiss & tell": "&" = "and".
- Stretch check: where race.py and Whisper's own alignment are 0.8 s+ apart over one or more rows in a row, the
  stretch takes the side whose rows were heard there (a lone row needs 3x the margin; our rows count less when they
  cannot be right: words squeezed into a blink or torn 2.5 s apart). aespa KISS N TELL 65.6 -> 75.0 %.

Tried and not kept: judging each row on its own by the heard words (Korean +1.3 but English -1.6, Malay -0.9);
judging by how well the timing AI's own sound scores fit at each start (English -2, Malay -2).

Quick check without the full run: `offeval.py` (in the bench folder) runs race.py's matching from the saved files,
1 s a song; it scores about 2 points under the full run, so it is for comparing changes only.

## Left to look at

- **Korean**: two singers over each other (ko-4: "And then all at once" / "the light the light"
  start 0.05 s apart in the team's file; race.py places rows one after another), "my Camouflage" sung twice and
  both copies one repeat late (ko-1), rap and the chant-like English rows (KIIIKIII "Pop off pop off flipsy baby", KISS OF LIFE's rap
  at 1:25-1:30 2-3 s early). Neither the timing AI nor a Korean speech model recognises them reliably.
- `ja-2` (TWS - SODA SODA): rows 56-62 are heard by the listening AI, but the matching inside that stretch still
  places them 2-4 s late. `ja-3` (aespa - KISS N TELL): the "Dee da da dee" rows are not heard at all.
- The 35 songs are mostly pop and ballads; other genres have no team references yet.

## Run it again

```
python bench\lyrics.py engine\maker D:\KaraBench\songs
powershell -ExecutionPolicy Bypass -File bench\bench.ps1 -Bench D:\KaraBench -Model medium
powershell -ExecutionPolicy Bypass -File bench\bench.ps1 -Bench D:\KaraBench -Model turbo
python bench\summarize.py D:\KaraBench\results.jsonl
```
