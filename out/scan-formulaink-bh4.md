# formulaink on scans: the wrong reading scores lower (BH4, 2026-12-15)

Reported by glyphdrill3-db via the coordinator: inkdrill.formulaink.one at 8ea6914, BH4 displays cut at 300 dpi,
the plainly wrong reading has the lower residual in at least 20 of 102.

Cases: glyphdrill3-db's for-inkdrill-20.json, 17 kept after they checked the print (6, 16, 17 out: both readings
wrong or ours nearly right). Truth = MathPix's LaTeX (14), mended to the print in 7 (\geqslant), 15 (\Lambda),
18 (]_ε) after looking at the prints. Crops rebuilt exactly by their rule (bh4/cases.py).

## Causes (in the code)

1. G2 scales the reading to the image's ink HEIGHT: the tallest glyph decides the scale. MathPix's \left( \right)
   are set twice the print's height; p110 (case 12): s 0.26 where 0.5 is the same type size, the formula 384 of
   737 px wide, elastic 0.324 + G5 0.098 = 0.422 against ours' 0.106. Seven of 17 cases are this (s <= 0.37).
2. Where the scale is right, G3's cost hardly tells right from wrong: ±2 rows, ±1 column, and a column used any
   number of times let almost any ink cover almost any ink (≡ for =, 2n for 2m cost a few pixels; case 4: ours
   squeezed to half the width scores lower).

## Measured (right reading lower, of 17)

| variant | of 17 |
|---|---|
| A today: scale by ink height | 0 |
| B scale by median glyph height | 7 |
| C scale by height and width together | 10 |
| H scale fixed at 0.5 | 7 |
| K components, CDM's unit with shape for identity (ten lines, constants fixed before the run) | 14 |

Kill line named before the run (coordinator, 2026-12-15): K fewer than 15 of 17, or below 95 % on PatentME.
K: 14 of 17. **The line fails; the scan fault stops here.** Why K falls short: the scan breaks glyphs apart, so
the image has more components than either rendering (case 1: 48 against 34; case 2: 60 against 42), and a
component count cannot tell a broken glyph from a missing one. CDM compares two renderings and never meets this.

PatentME (T-0179, 1,000 images, 5 seeds, own MathML reading against a random other row's, split by image-name
crc32) for A and C: NOT RUN to the end. Stopped after 50 minutes with its progress unknown; it no longer decided
anything once K had failed its line.

## What follows

- gd3 counts scan regions by text, as now; no residual of formulaink on a scan region is evidence.
- formulaink unchanged on main. Change 1 (C) alone is not committed: it does not make the test pass.
- Untried idea, not now (coordinator): join the scan's broken pieces before matching (or match one image glyph to
  several rendered pieces and back), which is what K lacks. Its first test: the component counts below must come
  together, and K's three losses (cases 1, 7, 14) must turn.

| case | image components | MathPix rendered | ours rendered |
|---|---|---|---|
| 0 | 32 | 28 | 30 |
| 1 | 48 | 34 | 40 |
| 2 | 60 | 42 | 38 |
| 7 | 20 | 21 | 20 |
| 12 | 31 | 31 | 28 |
| 14 | 38 | 33 | 32 |

Scripts and crops: work/run-files/scan/ (bh4/cases.py, scale.py, compk.py; pm/render.py, evalc.py), not committed.
