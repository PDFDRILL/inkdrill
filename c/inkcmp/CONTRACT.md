# inkcmp — interface contracts (written before the code)

`inkcmp` is the C version of inkdrill's judge: it compares two rendered pages by their ink and
reports residuals with enough detail to change the docmodel or a pdfdrill setting. It links
GLYPHDRILL3's sources and does not change them.

This file holds the contracts of units 1–3 and the draft of units 4–6 (registration, matching,
findings). Units 7–8 (docmodel join, LLM branch) get their contracts when they are started.

Common rules (GLYPHDRILL3 CLAUDE.md): coordinates 0-based, half-open, in page pixels; no image
or stream files, pages arrive on stdin through a pipe; no blob labelling on a full page; no
function call per pixel or per run; no n² search; fail loudly on malformed input.

Exit codes: 0 ok, 2 usage or invalid PGM header, 4 short input or trailing bytes, 5 out of memory.

## Unit 1 — load (`inkcmp/page.h`)

    int ic_page_from_pgm(FILE *in, uint32_t threshold, IcPage *page);
    int ic_page_write_rle(const IcPage *page, FILE *out);
    void ic_page_free(IcPage *page);

Input: one binary PGM (P5, maxval 255, `#` comments allowed in the header), exactly one page.
`threshold` 1..256; a pixel is ink when `pixel < threshold` (the rule of `gd3-adapter`).

Guarantees
- L1 `IcPage` holds `width`, `height`, `row_start[0..height]` and `spans` (x0, x1 pairs): row y
  has the runs `row_start[y] .. row_start[y+1]`, sorted, disjoint, non-empty, never adjacent.
  This is the layout `gd3_blocks()` and the sniffer's `GD3Page` take.
- L2 `ic_page_write_rle` writes a GD3RLE1 stream byte-identical to `gd3-adapter --pgm T`.
- L3 A bad header returns 2; a short page or any byte after the page returns 4. Nothing is
  repaired or guessed.
- L4 Two pages can be loaded in one process (no file-scope state).

CLI: `inkcmp rle [--threshold T] < page.pgm > page.gd3rle1` (test surface for L2/L3).

## Unit 2 — structure (GLYPHDRILL3 `src/layout/blocks.h`, called unchanged)

    gd3_blocks_opt(width, height, row_start, spans, opts, gx, gy, &blocks)

Guarantees
- S1 `inkcmp blocks` prints exactly what `gd3-adapter --pgm T | gd3-blocks` prints for the
  same page and the same `--gx/--gy` (byte-identical stdout).
- S2 The line height `lh` that unit 3 uses is `GD3Blocks.lh` of this call.

Not in this unit: lines, words and blobs from `layout/lines.c` and `sniff/`. Their only printer
in GLYPHDRILL3 is `gd3-bands`, which needs model files that are not in git, so they get a
unit of their own with a pixel oracle.

CLI: `inkcmp blocks [--threshold T] [--gx PX] [--gy PX] < page.pgm`.

## Unit 3 — white space (`inkcmp/white.h`)

    int ic_white(const IcPage *page, uint32_t min_w, uint32_t min_h, IcRects *out);
    int ic_space(const IcPage *page, uint32_t lh, const IcSpaceParams *params, IcSpace *out);

Definitions
- A white rectangle is maximal when none of its four sides can move outward (each side touches
  ink or the page edge). The set is a property of the page.
- Content box: the bounding box of all ink. Margins: the four distances from it to the page edge.
- Separator candidates: maximal white rectangles clipped to the content box.
  - vertical (`vsep`, a column gutter): height >= width, width >= `vsep_w` x lh,
    height >= `vsep_h` x lh, and it touches neither the left nor the right side of the content box.
  - horizontal (`hsep`, a gap between paragraphs or sections): width > height,
    width >= `hsep_w` x lh, height >= `hsep_h` x lh, and it touches neither the top nor the
    bottom of the content box.
- Selection: one greedy cover over both classes. Candidates in order of decreasing area (ties:
  y0, x0, y1, x1). A candidate c is compared with the rectangles already kept, in the order
  they were kept:
  - a kept rectangle spans c's full width: c loses the overlapping rows;
  - else it spans c's full height: c loses the overlapping columns;
    (the larger remaining part stays; ties: the upper / left one; the comparison starts again
    with the cut c, which must still be of a class);
  - else: c is dropped when the overlap is > `overlap` x area(c).
  At most `max_sep` rectangles are kept in total.
  Reason for the cuts, measured on drawn pages: without them a wide white band is reported
  again as many narrow rectangles that reach a few rows into the text below it, and a gutter is
  cut apart by the white after short lines.
- A horizontal separator is any wide white rectangle of the given size. That includes the white
  after a short last line joined with the line gaps above and below it, not only gaps between
  paragraphs.

Defaults: vsep_w 1.0, vsep_h 4.0, hsep_w 4.0, hsep_h 1.0, overlap 0.2, max_sep 64 (in total).
These numbers are assumptions until they are measured on real pages.

Guarantees
- W1 `ic_white(page, 1, 1)` returns every maximal white rectangle exactly once, in the order
  `gd3-white` prints them; `inkcmp white` is byte-identical to `gd3-white` on stdout.
- W2 With `min_w`/`min_h` it returns exactly those of W1 with width >= min_w and
  height >= min_h; `out->total` is still the count of all of them.
- W3 Content box and margins are exact; a page without ink is reported as `blank` with no
  separators.
- W4 Every separator is white (no ink pixel inside), lies inside the content box and meets the
  size and side rules above.
- W5 On a page with a clean column gutter of width >= vsep_w x lh between two text columns, the
  gutter is returned as one `vsep` covering the gutter's full width and the columns' common rows.
  A `vsep` narrower than the word gap also reports aligned word gaps ("rivers"); the default
  vsep_w 1.0 is above the drawn text's word gap (0.5 x lh).
- W6 Unit 3 does not depend on unit 2: `--lh PX` supplies the line height.

Known limit, not handled here: a skewed scan narrows every maximal rectangle across a gutter.
That needs the seam variant and is its own unit.

CLI:

    inkcmp white [--threshold T] < page.pgm            (the format of gd3-white)
    inkcmp space [--threshold T] [--lh PX] [--vsep-w F] [--vsep-h F] [--hsep-w F] [--hsep-h F]
                 [--overlap F] [--max-sep N] < page.pgm

    INKSPACE1 <width> <height> lh <LH> white <count of maximal white rectangles>
    blank                                  (only on a page without ink; then no further records)
    content <x0> <y0> <x1> <y1>
    margin <top> <bottom> <left> <right>
    vsep <x0> <y0> <x1> <y1>               (sorted by x0, y0, x1, y1)
    hsep <x0> <y0> <x1> <y1>               (sorted by y0, x0, y1, x1)
    end <vseps> <hseps>

## Units 4–6 — the comparison (DRAFT, T-0148, 2026-11-16)

Document A is the original (the published PDF), and B is its reading rendered again. Both are
rendered at the same dpi and threshold. B page p is compared with A pages p-1, p and p+1, which
arrive on stdin as one stream:

    inkcmp compare [--threshold T] --a-pages N < A(p-1) A(p) A(p+1) B(p)   (N = 2 or 3 at the ends)

The PGMs are concatenated, as `gs -sOutputFile=%stdout` writes them. `lh` is GD3Blocks.lh of A
page p, and `q = ceil(lh / 4)`. Lines come from unit 2. A's lines are shifted into page p's frame
by whole page heights.

Evidence: scratch measurements on spent documents (work/run-files/inkcmp-unit4 and t0148-compare,
reported in drillgroup T-0148). G-R2 passed 3 of 4 fresh documents, and its failure was two merged
columns. Per-glyph XOR at t = 1 put every paired planted swap (b/d, l/1, =/-, x/×, a dropped
prime; 27 lines) at 164 px or more, while 2126 of 2146 unchanged lines were 0.

### Unit 4 — registration (`inkcmp/register.h`): in place

The judge renders the reading in place (coordinator, T-0148, 2026-11-16). Each lines.json line is a
standalone snippet; all snippets of a page go into one pdflatex run (one page per line).

Pass 1 renders every line page in one gs call at 400 dpi and takes each line's ink height. Pass 2
re-sets every line whose height ratio to the original's ink inside the region is off by >= 3%
with `\scalebox`, and renders all of them in one gs call at 400 dpi. Each line raster is then
placed with its ink box's top-left on the top-left of the original's ink box inside the region
(MathPix px → page px per page and per axis; CropBox frame).

Registration is therefore per line by construction. G-R2's segment search remains only for
readings that have no region boxes.

Measured (scratch, 2207.03560 p1, MathPix, both sides CM):
- 72 of 83 lines have glyph residual 0;
- the other 11 are real reading differences: quotes, lost bold/italic/small caps, a spurious
  space, a lost dagger, a caption formula;
- in-memory rescaling from one 600-dpi render gives 20 of 83 instead, so it is not used;
- cost: pdflatex 0.46 + 1.55 s and gs 0.45 s per page (above the board's 1 s; the second
  pdflatex should cover only the rescaled lines).

Guarantees
- R1 Every line of the reading has exactly one placement or one refusal: a LaTeX error, or no ink
  in its region on either side. A refusal is a finding, never a silent drop.
- R2 A page rendered from its own text layer, in its own fonts, places every line with offset 0.

### Unit 5 — matching (`inkcmp/match.h`)

Each pair (a, b) is matched glyph by glyph inside the two line crops. Labelling inside a line crop
is allowed: the rule against full-page labelling is GLYPHDRILL3's, and inkdrill's C works on crops
(coordinator, 2026-11-16).

1. Words: each line is cut at white column runs >= ceil(lh/4). When A and B have the same number
   of words, each B word is mapped onto its A word by its own x-offset and x-scale (A width / B
   width): justification and font expansion (2207.03560: the original's words are ~2% wider at
   the same height). Otherwise the line is compared without word mapping.
   - This answers the measured tail: in all 4 unchanged lines with nonzero XOR, a group of glyphs
     sat more than 3 px along the line from the line offset.
   - Following the drift glyph by glyph was tried twice and was worse (17 nonzero lines instead of 4).
2. Components: 8-connected, from the crop's spans (union-find over runs, so no per-pixel calls).
3. Each B component gets a candidate A component when:
   - its box size is within 2 px;
   - its box position is within 3 px after the word's (dx, dy);
   - the candidates come from a window sweep over components sorted by x0, which is linear.
4. The best candidate and a shift in [-2, 2]^2 give the least XOR. A pixel counts in the XOR only
   when it lies more than t = 1 px from the other side's ink. This is computed on runs.
5. Each A component without a partner is matched the same way, from A's side.

Guarantees
- M1 A against itself: every XOR is 0.
- M2 XOR is symmetric under exchanging A and B (computed on both sides).
- M3 A component whose box exceeds the window is never matched; it is reported, never dropped.

**Born-digital branch: phase-exact per glyph** (scratch, T-0148, 2026-11-16).
- The snippet preamble takes the original's text family from pdffonts:
  - Times/Nimbus → times;
  - Helvetica → helvet;
  - Palatino → newpxtext;
  - CM/LM → default.
  Unmapped families are reported.
- Glyph origins come from both content streams (mutool stext `<char x y>`).
- Both sides are rendered unhinted by poppler at 8 x 400 dpi; the original is rendered per line crop. Ghostscript hints
  Type 1 stems at 400 dpi, and -dGridFitTT=0 does not stop it.
- Each glyph is point-sampled onto the original's 400-dpi grid at its own fractional origin, with offset -0.5/8 px.
- Score per glyph: "solid" residual, the differing pixels whose 2x2 block differs entirely, at t = 0. This removes the
  1-px edge flips that remain from about 0.06 px of position difference.
- Measured on 040123 p2 (pdfTeX, Times, MathPix lines.json):
  - 2426 glyphs on lines without style loss: solid max 3;
  - 12 planted single-letter swaps: solid 11-277 (n→u 11 and 14, e→c 17 and 18, r→t 23, h→b 25, all others ≥ 116);
  - lines where MathPix lost italics or bold, or a mono URL (no family mapping): 168 glyphs ≥ 10, all real findings.
- XOR at t = 1, the same-font route above, misses n→u in Times (10 px). Glyph labels and Reeb signatures across fonts
  were measured and do not carry: 68% label agreement, and Reeb is noisy under phase.

**Threshold frozen at solid >= 7 per glyph** (2026-11-16, before the fresh-page run).
Fresh plants (seed 11, 12 per page) on pages not used to find the threshold. Same run:
- glyphs paired by position (x order plus text alignment);
- each line set at the original's text size (content stream);
- link annotations hidden;
- a glyph whose original font class differs from the reading's counts as a style finding: bold, italic, mono, or
  maths against text;
  - **changed 2026-11-22 (T-0158):** a flagged pair whose two characters differ is a glyph finding whatever the
    faces. It stays a style finding only when one side is U+FFFD (unknown character), or the two are one letter in
    two cases with small caps on one side (small caps lost). Before, a reading's b for the page's a read as style
    when the faces differed, and the residual missed it;
  - **changed 2026-11-24 (T-0158 J1): a pair in the wrong place is a glyph finding, however equal its ink.** Each
    pair is compared lying on its own origin, so a script on the wrong side of its base read as equal ink:
    arxiv.1710.04811's `\bigr)_{2}` for the page's `\right)^2` scored residual 0. Now the pair's vertical origin
    offset (page minus rendered) is set against the median offset of its 4 nearest page neighbours and against the
    line's median. The smaller difference, as a share of the page glyph's size, is the G line's 17th field `place`.
    Over PLACE = 0.5 the pair is flagged and a glyph finding, also counted as `misplaced` in JUDGE1. That holds in an
    unmeasurable face too, because the place is read from the page's text, not from a font program. On a synthetic
    CM page the J1 reading reads -1.47 and `\sin_2` for `\sin^2` reads -0.84. On the 49 board jobs, no pair that was
    not already a finding reads between 0.40 and 0.5;
  - **changed 2026-11-26: a line of several printed rows pairs row by row** (`printed_rows`). Its glyphs are cut into
    bands by vertical overlap, scripts chaining to their base. When both sides have the same number of bands (at
    least 2), band for band of similar size (glyph counts within 30 %, or 2), both are ordered band by band, x
    within a band. Before, both sides were sorted by x alone: rows interleave, and a print that packs one row tighter
    than the judge sets it interleaves them otherwise, so every row left glyphs unpaired on both sides. The judge does
    not fit a row's width to its box (B3: it never scaled lines). Order only changes which glyphs pair; each pair is
    still compared at its own origin, and a missing glyph stays unpaired.
    - The row order is kept only where it pairs more glyphs than the x order; ties keep the x order (`choose_order`,
      2026-11-26). Board state 83 found one row worse: lib:1a36bfe66b9c p154 Gemma4, 0.0031 → 0.0044. On its L3 a
      prime touches the main band on the page but sits above it in the reading. In row order the page's ϕ (U+03D5)
      and the reading's φ (U+03C6), equal ink, met a 2-against-1 replace and went unpaired. With the rule that row is
      identical to the old judge again.
    - Measured: 1511.08771 p2709 Gemma4 (Table 560, an aligned cell of 4 rows): unpaired 714/714 → 1/1, residual
      0.6490 → 0.0043; its 205 glyph findings were cross-row pairs. On the 49 board jobs one row moves: lib:c57ac038ae5f
      p293 MathPix 0.0380 → 0.0169 (12/12 unpaired → 0 on L18 and L28, whose reading equals the print).
  - before the place is read, same-character twins in formula lines are re-paired by position (`twins`). The x sort
    pairs a numerator and denominator glyph at one x crosswise, and a page glyph of the row above (inside the region)
    can take a rendered glyph whose own partner it leaves unpaired. A twin trades partners only within its partner's
    column (half its size in x), and a character keeps as many pairs as it had;
- Euler maths mapped to eulervm.

| page | equal-text glyphs | style findings | other flags | plants flagged |
|---|---|---|---|---|
| 2207.03560 p1, CM | 4095 | 132 | 0 | 16/17, missed n→u (solid 2, 9 pt) |
| 1604.04795 p2, Times | 4829 | 303 | 0 | 15/15 |
| 1407.4737 p2, URW Palladio + Euler | 2547 | 134 | 40 (37 maths: display layout, Euler glyph sources; 3 text in one heading) | 31/31* |

\* The 32nd "plant" is φ against ϕ with identical ink (a codepoint label), not a swap.

Open:
- the 9 pt miss needs a measure that keeps 2-px strokes (solid 2x2 discards them), tested on new plants;
- displayed maths needs its own comparison;
- cost per page (1604.04795 p2, 100 lines): pdflatex 0.71 s, the reading's line pages at 8x in one poppler call 3.26 s,
  the original's line crops at 8x, one call per line, 18.33 s. That is about 22 s against the board's 1 s, before the
  sampling. A C judge would rasterise the original's glyphs from their embedded font programs at their origins
  (U9's type1 → charstring → scan route), not render pages.

**Command (2026-11-17).** `bin/inkcmp-judge <original.pdf> <page> <lines.json> [--work DIR]` (`inkdrill/judge.py`)
is this born-digital branch exactly as measured above: UP 8, OX = OY = -1/16, ink < 154, threshold 7, bp -> TeX pt.
On 040123 p2 its `G` lines equal the scratch runs line for line, clean and planted (2857 glyphs, 176 and 185
flagged), in 7.5 s. `tests/test_judge.py` makes a CM page with pdflatex and plants one letter per line. The clean
reading gets 0 flags. 7 of 8 plants are flagged, and nothing else is. e->c at 10 pt (crossbar, solid 4) is the
thin-stroke miss, and an expected-failure test holds it open.

**Judge fixes from the first board run (2026-11-17, rule 4).**
- **Unicode.** Line text goes through `latex_text` before pdflatex:
  - characters pdflatex cannot set (U+2212, Greek, arrows, x, euro, ...) become LaTeX, with maths mode tracked;
  - compatibility forms (ligatures, full-width) are NFKC-normalised;
  - raw `%`, `#` (and `&` outside maths) are escaped.
  - Text-layer readers write the real U+2212 and a raw `%` (MathPix writes LaTeX). One such line had ended the
    whole snippet document: board pages 0864 p4 and lib:88d76967110e p170 paired 0 glyphs. They now pair 3738 and
    5023 glyphs, with 0 lines not compiled.
- **Isolation.** A line pdflatex still cannot set (e.g. Cyrillic, Thai) is reported as `N L<i> NOT_COMPILED
  <error>`. It is set aside, an empty page keeps the numbering, and the run is repeated up to 12 times, so the
  other lines still pair. The culprit is the line named in "on input line N" when the error gives one.
- **Output.** JUDGE1 gains `not_compiled`, and a final line `STATUS OK|NOT_COMPILED|NO_TEXT|FONT_UNMAPPED` follows. A
  page with 0 pairs has no residual.
- **Fonts.**
  - Linux Libertine/Biolinum is mapped (`\usepackage{libertine}`), with its style suffixes (B bold, I italic).
  - A page whose text glyphs are mostly in a family with no TeX equivalent is `FONT_UNMAPPED`: no XOR is
    measured, because same-font comparison does not apply.
  - **changed 2026-11-28 (coordinator: the scan route's BLIND class): `shape` and `shape_labelled` in SCAN1, beside the
    residual.**
    - The route counts topology. A substitution with the same topology (t/n, n/u, l/1) costs nothing, so on
      lib:fe56cd934435 p56 ours' 1/l/t/z for the scan's broken italic i ranked ahead of MathPix's correct reading.
    - `shape` counts the page components whose reading the page's own shapes contradict. Each page component gets
      the character the reading sets on it (the reading's own snippet is read for that; the page's text layer never
      is, G1).
    - A component is counted when its nearest like-sized neighbour (12 x 12 bitmaps, Hamming distance plus 20 x the
      aspect difference) carries another character, strictly nearer than its own character's nearest. A character set
      once on the page is not judged. `shape_labelled` is the number of components compared.
    - It is a CONSISTENCY COUNT AMONG THE PAGE'S OWN SHAPES, NOT AN ERROR RATE. It is outside the residual and outside
      the per-line cap, because a line's count depends on the other lines' labels. It also appears per component as
      `S L<i> shape <char> <neighbour's char> x y`.
    - Gate:
      - (i) fe56: MathPix 41, Gemma4 40, ours 71, of 1317-1336 compared.
      - (ii) 5 % of letters swapped raises it on all 28 measured pages (held-out and sensitivity sets; CN208060706U
        NOT RUN).
      - (iii) the residual and every other SCAN1 count is identical to 1eedeaa/378eeab on 213 outputs (board scans,
        held-out, sensitivity, line removals).
      - (iv) born rows: 49 jobs byte-identical.
    - Board scans, MathPix / ours / Gemma4: US6100897A p18 2 / 58 / 9; fe56 41 / 71 / 40; alex1 p21 43 / 67 / 54.
  - **changed 2026-11-28 (pdfdrill-51, board 119 lib:c9daf79960c3 p68 L17): page_rules' "tight" uses the tallest glyph.**
    - The page's \underline{Map} paired on the page side. The rendered underline (128 x 3 px) failed the tight test:
      glyphs within half their own height must cover >= 80 % of the bar. M and p did, at 19 and 6 px over;
      a, 18.5 px over a 30 px glyph, did not, so the cover was 74 % and the bar counted as missing.
    - An underline sits at a fixed depth under the baseline, so "tight" now means half the TALLEST glyph over the bar.
    - Board, 49 jobs: c9da p68 MathPix and Gemma4 rules_missing 1 -> 0 (both write \underline); ours unchanged, since
      its reading has no \underline. pdfdrill-51's reading with it: rules_missing 1 -> 0.
  - **changed 2026-11-28 (pdfdrill-51, board 117 0864 p4): a page glyph's own ink beyond its quad is no page rule.**
    - On 0864 p4, the rotated italic F of the y-axis labels "F^_0 : Greedy - Opus" (L168, L169) reaches 3.6 and
      4.4 px past its quad's top.
    - The C stage gave that 9 x 3, 17 px piece (joined to glyph ink, touch 2) as an uncovered component, and
      page_rules kept it, so it counted as a missing rule in every column. The page draws no vector object there
      (pdfdrill-51: none within 4 pt).
    - `not_page_glyphs` drops a component that is joined to covered ink and lies within OWN_PAD_A (5 px) of one page
      quad, as `glyph_piece` does on the rendered side. OWN_PAD stays 2 there.
    - Board, 49 jobs: only the 3 jobs on 0864 p4 differ, rules_a 2 -> 0 and rules_missing 2 -> 0 in each column.
  - **changed 2026-11-28 (coordinator: the scan route rewarded omission): words aligned, a line capped at its absence.**
    - A correctly read line could cost more than leaving it out. On alex1 p21, MathPix's correct "(9.16), (9.22), (9.24)
      and (9.26)" line cost 29 findings, so a reading without it scored better.
    - Alignment (`align`): the cheap form of Document Image Decoding's alignment.
      - A dynamic programme over word widths pairs 1:1, 2:1 and 1:n up to PAGE_JOIN (12).
      - Costs are in median-word widths: a word left alone costs its own width, so absorbing a dropped word costs at
        least its ink.
      - Rendered widths are scaled by the two lines' extents.
      - Inside a group of as many components on both sides, the k-th pairs with the k-th; otherwise by extent.
      - Word gaps per line: the larger of 0.35 of the median height and Otsu's split of the line's gaps.
    - Cap: a line costs at most the page ink it owns. A line at the cap is `N L<i> CAPPED`, and SCAN1 carries `capped`
      and `capped_comps`, so it is never hidden.
    - Population from the page alone: every component up to text size, bounded by the upper-half median height. It
      used to move with the reading, and a line taken out took its small print out of the count.
    - Gate (coordinator):
      - (a) 95 line removals on 19 pages: none scores below keeping; 14 equal, all capped.
      - (b) 5 % of words dropped and 5 % of letters swapped score worse on every measured page but one: dropping
        on lib:d8a2bb86b4e5 p2, 0.8789 against 0.8922. Accepted because part of it is legitimate: 3 of its 10
        components come from "ZZ TOBE" -> "ZZ", MathPix's misreading of the "ZZ TOP" logo. The other 7 are not:
        "JUST GOT PAID" -> "GOT PAID" 5 -> 1, "BACKDOOR LOVE AFFAIR" -> "LOVE AFFAIR" 2 -> 1, "WAITIN' FOR THE BUS"
        -> "FOR THE BUS" 3 -> 2, "All Rights Reserved" -> "All" 3 -> 2. The page sets each italic contents entry as
        one blob word, which the alignment cannot split, so the remaining words cover the dropped word's ink.
      - (c) born rows: 49 jobs byte-identical.
      - (d) cam-cocuma87 p8 0.179 -> 0.127 and lib:b3a3f448df2a p6 0.237 -> 0.196, both better than b644536.
        Their earlier rises came from lines whose letters stand apart (60 page "words" against 13), which 1:2 joins
        left half unmatched.
    - Board scans, MathPix / ours / Gemma4: US6100897A p18 0.0710 / 0.1112 / 0.0775; lib:fe56cd934435 p56
      0.0856 / 0.0696 / 0.0903; alex1 p21 0.0562 / 0.0914 / 0.1167. Capped lines are counted in each row.
    - fe56: ours ranks ahead of MathPix, and it is NOT a better reading. Ours reads the italic caption of Figure 30
      as "FtcvRE 30. F1ndzng the palh ... lfepard runntng ... lemt dutance" and costs 1 + 1 + 3 + 5; MathPix reads it
      right and costs 11 + 8 + 7 + 9. The scan's italic i's are broken and have no dot. MathPix's correct i's carry
      dots that land on no ink (invented); ours' 1, l and z have no dot, and those substitutions are the route's
      BLIND class. The route measures agreement with the ink, not correctness.
    - Held-out: lib:b73e785c2374 is left out, since its "MathPix" is pdfdrill output (the coordinator, 2026-11-28).
    - Alternatives not tried: matching the reading glyph by glyph against the page's components (a character-level
      alignment, which no page word segmentation can defeat), and comparing ink pixels inside each aligned group.
  - **changed 2026-11-28 (held-out check of 8efc31e): the scan route counts all ink under a line, and leaves out
    lines TeX cannot set.**
    - Test: 17 library scans outside the board (dated personal scans left out), MathPix readings, 5 % of words dropped
      or of letters swapped (seed 1).
    - Red under 8efc31e, and under the old route too:
      - lib:d8a2bb86b4e5 p2: dropping words scored better.
      - CN208060706U p3: swapping letters scored better. pdflatex drops Chinese, so its ink was missing, and a reading
        garbled into Latin covered it.
    - Now:
      - a line with characters pdflatex drops is `N L<i> UNSETTABLE`, and its ink is out of the count;
      - a page with more such ink than measured ink is `residual NOT_RUN`, `STATUS UNSETTABLE`;
      - all ink under a placed line counts, not only text-like ink, so ink a dropped word leaves is missing whatever
        its height. That separates 1511.08771 p2709's swap (0.1477 -> 0.1481), which tied.
    - Held-out: 15 of 16 measured pages rank both perturbations worse, and CN208060706U is NOT_RUN. MathPix reaches
      half of the old route's residual on 4 of 16 only (BH4, cgr_88, 1103899720, lib:bfd866e22509; on the
      board's 3 scans it does).
    - Still red: lib:d8a2bb86b4e5 p2, a contents page whose small print the scan merges into blobs (residual 1.07).
      Three fixes were tried and dropped: x stretch bounded, invented tested by overlap (it blunted swaps on 2 other
      pages), and lines of blobs left out.
    - Board scans: MathPix 0.1163 / 0.1385 / 0.1787 (8efc31e: 0.1147 / 0.1436 / 0.1837); column order unchanged.
  - **changed 2026-11-28 (board 115 1805.01788 p3 L100): Libertine's italic g, drawn as afii10069.ital, is g.** The 2018
    libertine package set italic g with the single-storey glyph named afii10069.ital, shared with Cyrillic italic de,
    so its ToUnicode says U+0434. A correct g was then another character and a glyph finding. `variant_letters` reads
    it as g; its outline is today's LibertineMathMI u1D454, point for point.
    - pdfdrill 6ca55128's log_2 reading: glyph 1 -> 0, style 0 -> 1. The g alone is xor 0. Its window holds the o,
      which the reading's maths italic sets 2 px further left than the page's text italic.
    - Board, 49 jobs: only 1805 p3 differs, in all 3 columns: one glyph finding becomes style (ours 25 -> 24,
      MathPix 6 -> 5, Gemma4 3 -> 2).
    - The call site is held by that board row: today's libertine sets g, so no fixture can draw this glyph.
  - **checked 2027-01-02 on 50 pages never seen before (seed 20270103, judge and scripts frozen first, one run): 5 of 14 kinds pass.**
    Found at their own place, gate 80 %: = as - 197 of 232, - as + 119 of 143, - as = 127 of 143, + as - 118 of 138, + as = 121 of 138
    pass; e as c 25 of 37, x as B 184 of 241, letter as o 177 of 241, digit 186 of 239, Greek 107 of 138 fail; too many: + 80 of 232,
    - 113 of 232, B 151 of 277, 2 107 of 277 fail. Right displays: 78 of 119 without a finding; invented 522, holes 38, cell 2.
    Seen afterwards, no gate result: 18 of the 119 right displays have a region that covers less than half of the truth's box. They carry
    328 of the 562 findings, and planted errors in them are mostly missed. In the other 101 the ten older kinds reach 83 to 100 %, the
    four of a sign too many 31 to 55 %. 363d1f6 on the same plants: + 55, - 112, B 140, 2 67; the older kinds equal but Greek 106.
  - **changed 2027-01-02 (scan route): a sign too many in a display is charged (`superfluous`); `\cancel` is set.** A rendered component whose
    page ink is all another character's, of that one's size and not of its own, is "invented". Not where ink of its size that no character
    of that size stands on is near: there the map is off. Planted signs too many found at their place, 363d1f6 -> now, ibm50c and the
    fresh 50 (development): + 44 -> 65 of 162, 35 -> 65 of 197; - 87 -> 91 of 162, 82 -> 97 of 197; B 93 -> 103 of 172, 143 -> 155 of 241;
    2 47 -> 83 of 172, 59 -> 104 of 241. Most are still missed or charged elsewhere in the display. The ten older kinds: none lower by more
    than one (- as = 115 -> 114 of 129, + as = 117 -> 116 of 120, fresh 50). Displays right by truth: four findings more, all on the fresh
    50 (invented 117 -> 121), none without a finding lost. A reading that strikes a term gets the cancel package: the display was drawn as
    its source text (0108158_page07: 291 findings -> 8).
  - **changed 2027-01-02 (scan route, coordinator): pale ink, and a display's words as rigid pieces (`pale_ink`, `piece_warp`).** False
    findings on right readings. A component "invented", or short of its holes, at the page's own cut is looked for at the lighter cuts
    170 and 200: its size, its place, its holes, on no other component's ink, and not where the shape test says the ink is another
    character's. A display whose map leaves a letter off its ink is mapped once more, each word a rigid piece at the page's scale; taken
    only where it puts more letters on ink. Text lines keep their map (pieces made about 20 pages of ibm50c worse there).
    Displays right by truth, nothing planted, c944e10 -> now: 86 of ibm50c: invented 105 -> 53, holes 9 -> 2, cell 0 -> 0, without any
    finding 50 -> 61; 111 of the fresh 50 (seed 20270101, development since): 187 -> 117, 42 -> 18, 2 -> 3, 56 -> 79.
    Planted errors found at their own place, c944e10 -> now, ibm50c and the fresh 50: e as c 11 -> 12 of 13, 29 -> 30 of 40; = as - 151 ->
    153 of 162, 171 -> 180 of 197; - as + 89 -> 93 of 96, 102 -> 113 of 129; - as = 91 -> 93 of 96, 105 -> 115 of 129; + as - 91 -> 90 of
    94, 103 -> 113 of 120; + as = 94 -> 94 of 94, 117 -> 117 of 120; B 120 -> 125 of 144, 174 -> 182 of 221; o 125 -> 127 of 144, 168 ->
    175 of 221; digit 123 -> 128 of 153, 169 -> 174 of 227; Greek 95 -> 99 of 108, 123 -> 133 of 155. The fresh check of c944e10, run
    once, passes 4 of 10 kinds (80 %) by this count, not 6 as first reported by the rise of the display's count. The locating script was
    corrected after its first result (digits read as coordinates; the replaced character's box left out) and is frozen since:
    sha256 802743e64ae8. The check's scripts are in tests/frozen-check, unchanged for the next fresh pages.
    CPU per ibm50c page 8.89 -> 9.25 s (1.04). Five open board pages, four columns: 20 of 20 rows lower.
  - **changed 2027-01-02: a stand-in page's maths font without a copy is exempt as its text fonts are (`no_copy`).** An OpenType maths
    font but Latin Modern Math is set in Computer Modern, another design, so on a page marked OK_STANDIN its right signs are no glyph
    findings; another sign stays one. A maths letter whose ToUnicode kept the low 16 bits of its code is read whole (`whole_code`).
    The 7 stand-in pages of 720 with such a font, glyph findings: 94 -> 0, 10 -> 8, 6 -> 0, 79 -> 23, 98 -> 28, 17 -> 4, 21 -> 2;
    13 wrong signs planted on two of them are all charged.
  - **changed 2027-01-02: maths the page prints scaled keeps the page's design (`scaled_maths`); the letters name the text family.**
    A table or figure shrunk as a whole prints CMMI10 and CMR10 at 7 pt, where LaTeX takes the thicker 7 pt designs; each such size is
    declared with the page's design, from three glyphs on, and not where the page prints LaTeX's own design next to it. And where CM wins
    the family vote, another family with more letters takes it: CM's digits and signs are any page's maths (1 of 837 pages). Against
    cd9cf2e, one reading: 45 of 720 pages touched, glyph findings 1,857 -> 1,373, 16 better, none worse; 845e91831319 p10 117 -> 0, and
    16 planted errors there all count. A font name that is not UTF-8 no longer ends the run (c494660bfae1 p2 had no score).
  - **changed 2027-01-01: a digit the page set as text and the reading wrote in maths is a style finding (`text_digit`).**
    `maths_digit` knew one direction only. A digit or point printed in the page's text face (Times, DejaVu Serif) and read in maths
    is drawn in Computer Modern by the judge, and was charged as a glyph. Only the same character, and not on a CM page. ctandrill-88's
    20 pages, two readings: glyph findings 550 -> 500 and 635 -> 499, as many more style findings, no other G row changed. Still
    charged: 845e91831319 p10, whose family is taken for cm beside DejaVu Serif text.
  - **changed 2027-01-01 (audit A17): a page in kpfonts is set in kpfonts.** FAMILIES had no entry for Kp-Regular, so the
    page was set in the Computer Modern stand-in and every letter's shape counted. 136ffa025d24 p62, one reading: flagged 1026 -> 69
    of 1299, style 46 -> 0, OK_STANDIN -> OK. 67 of the 69 are brackets the page sets large (Kp--M-Ex) and the reading
    plain. No page of bornmp (100) or the board (28) holds the font; the light weight (Kp-Light-*) stays unmapped. Pages
    still in no TeX family here: 7 of bornmp's 100, 1 of the board's 28.
  - **changed 2027-01-01: ink a little off every letter (`WIDE_FIT`, `cellshape.py`).** A letter whose ink stands 31 to 34 from the
    nearest template is charged where the one set is 50 or more further off. Planted errors found on development pages (ibm50c /
    ibm50d / ibm50f): a letter as B 120 -> 123 of 144 / 104 -> 105 of 122 / 94 -> 105 of 129, a Greek letter as delta 91 -> 94 of
    108 / 69 -> 73 of 85 / 68 -> 69 of 76; no kind lower. Character findings on right displays unchanged: 4 in 176, 2 in 174 and, on
    ibm50f, left out of the entry below, 8 (in 5 of 147 displays; 497a299: 8 in 6). One of 24 open pages +0.0004.
  - **changed 2027-01-01 (coordinator, after A20): a line that breaks a word off the page's; e as c; rows beside a brace or
    touching; the scale of a page of one or two lines.**
    - **Line breaks (`line_warp`).** A right line that ends a word early or late was mapped end to end, and most of its letters
      were charged: since 560b7f8 (2026-12-26), which alone raises five open pages over its parent (0.108 -> 0.256, 0.100 ->
      0.177, 0.376 -> 0.457, 0.135 -> 0.187, 0.095 -> 0.150). Where under 0.9 of a line's letters stand on ink of their own
      size, it is also mapped without up to 3 words at one end, and that map is taken where 0.15 of its letters more hold. The
      moved word stays charged (coordinator: a word on the wrong line is a real, small error). A right page with one word moved:
      0.0893 -> 0.0099, unmoved 0.0000 (a test).
    - The number of holes at the lightest cut (200) is evidence (`RING_MARGIN`): an e's bar is paper at 128 and closes its ring at
      200. ibm50c: 77 of 77 right c have no hole there, 47 of 47 right e have one. A set s is left out, its bows close.
    - `row_parts` leaves out ink as tall as the display (a brace beside its rows), and parts rows that touch where the cuts
      stand least inside components and the rows come nearest to the rendering's heights (`touching_cuts`).
    - A sign may stand 40, not 30, from the one the ink fits (`SIGN_FIT`).
    - `page_scale` with fewer than PAGE_SCALE_LINES lines: the lines whose width and height ratios agree, not letter heights,
      which a scan's broken letters halve.
    - Planted errors found, 497a299 -> this, on ibm50c / ibm50d / ibm50f (38 pages), **all three seen in development**: e as c
      1 -> 12 of 13 / 1 -> 13 of 16 / 2 -> 8 of 9; = as - 146 -> 149 of 162 / 137 -> 138 of 158 / 101 -> 113 of 127; - as + 87 -> 88 of
      96 / 65 -> 67 of 76 / 62 -> 71 of 79; a letter as B 121 -> 120 of 144 / 102 -> 104 of 122 / 90 -> 94 of 129; a letter as o
      118 -> 124 of 144 / 89 -> 99 of 122 / 88 -> 96 of 129. Cell findings on right displays: 4 on 176 (ibm50c), 2 on 174 (ibm50d).
    - 24 open scan pages (11 of ibm50c, 11 of ibm50d, 2 of ibm50f; the row and line rules were set on them): mean 0.1311 ->
      0.1132, 9 lower, one +0.0003.
    - The one run on fresh pages was before the line-break and page-scale changes (ibm50f, 29 pages with 3 lines or more, one
      of them a development page): e as c 7 of 8, = as - 101 of 114, - as + 61 of 72. **Below 8 of 10: a letter as B 85 of 115, a
      letter as o 88 of 115, and displays of several rows: = as - 8 of 15, - as + 14 of 19, a letter as B 17 of 23.**
  - **changed 2027-01-01 (ledger A20): a sign or letter for another is charged in a display (`inkdrill/cellshape.py`).**
    - A minus for an equals sign or a plus for a minus has no missing ink, no invented ink and the same holes, so it cost nothing.
      Each character's page ink is now compared, by size and 12 x 12 bitmap, with the character as rendered and with 185
      others (`cell_templates.json`, written by `tools/cell_templates.py`). Output: `S L<i> cell <set> <ink> <x> <y>`, `SCAN1 cells n`.
      A cell counts once; a character already charged is not charged again. Maths lines only; the glyph route is as before.
    - The other way round: an "invented" or "holes" finding is withdrawn where the ink fits the character set best.
    - One planted error per display, charged before -> after, MathPix readings. ibm50c (176 displays) set the limits;
      ibm50d (174) did not, though its totals were seen once before the last rules (withdrawal, `HELD`):

      | planted | ibm50c | ibm50d |
      |---|---|---|
      | = as - | 34 -> 146 of 162 | 24 -> 137 of 158 |
      | - as + | 2 -> 87 of 96 | 2 -> 65 of 76 |
      | - as = | 45 -> 88 of 96 | 35 -> 70 of 76 |
      | + as - | 10 -> 88 of 94 | 6 -> 68 of 75 |
      | + as = | 87 -> 91 of 94 | 71 -> 70 of 75 |
      | a letter as B | 42 -> 121 of 144 | 27 -> 102 of 122 |
      | a letter as o | 41 -> 118 of 144 | 37 -> 89 of 122 |
      | a digit as another | 25 -> 124 of 153 | 22 -> 103 of 131 |
      | a Greek letter as delta | 20 -> 90 of 108 | 13 -> 68 of 85 |
      | e as c | 0 -> 1 of 13 | (not measured) -> 1 of 16 |
    - The unplanted readings: mean residual 0.0775 -> 0.0760 and 0.0838 -> 0.0823; `cell` findings in 5 of 176 and 2 of 174
      displays. 24 ibm50 pages, one LLM reading: 0.1323 -> 0.1311, 16 lower, 1 higher (+0.0028: 0002133_page05, a matrix inside
      aligned rows, whose map does not hold: 8 findings, all wrong).
    - Not seen: two characters set on one piece of ink. In the test's display with a row too many, u = v of the extra row
      stand on a sum's n = 1; its charge fell from 11 findings to 3, as the 8 others were characters that are on the page.
      The 19 displays with a row twice are all still charged (median 101 -> 84 findings).
    - On those 24 harder pages, displays of several rows: = as - 1 -> 12 of 17, - as + 0 -> 7 of 10, a letter as B
      1 -> 6 of 10; a term added 17 -> 15 of 17 (one of the two had been charged for a neighbour's filled hole only).
  - **changed 2027-01-01 (coordinator, from ocrllm-bb's scans): a display's rows are mapped one by one (`row_parts`).**
    - A reading of n rows (aligned, gathered, split, align, gather; no environment inside another) states no row pitch.
      Set at TeX's own, one map over all rows stretched the letters with the gaps where the page's rows stand farther
      apart, and one column profile over all rows followed none of them. The n - 1 widest white bands cut the page's ink and the
      rendering into rows; row k is mapped onto row k as a line of its own, where all heights agree within ROW_SPREAD.
    - 24 open ibm50 pages, one reading: mean residual 0.1713 -> 0.1323, 8 pages lower, 1 higher (+0.0013), 15 the same;
      0112086_page09 0.525 -> 0.044. 0005012_page05 equals the reading split by hand (0.0570).
    - Planted in the 19 displays of several rows, charged before -> after: a row twice at the end 17 -> 19 of 19, two rows swapped
      16 -> 18 of 19, a row's content twice 16 -> 18 of 19, a term added 13 -> 17 of 17, a row dropped 9 -> 9 of 10, + as = 5 -> 7 of 9.
    - Not seen, as in displays of one row (= as - 7 of 50, a letter as B 2 of 19, - as + 0 of 18 there, before and
      after): = as - (1 of 17), a letter as B (1 of 10; the scans' letters are in pieces), - as + (0 of 10). The
      former 10 of 17 and 4 of 10 came with 5 and 5 that got cheaper: noise of the one map, no sight.
    - Not reached: displays with an array, cases or matrix inside, and tables.
  - **changed 2026-11-28 (board 114, the scan floor): the scan route sets the reading closer to a scan.**
    - Rule 6. OCR evaluations (ISRI/UNLV ocreval, OCR-D dinglehopper) compare text with ground-truth text and never
      with ink. The closest ink method is Document Image Decoding (Kopec and Chou, Xerox): it aligns a transcription
      with the image glyph by glyph, using templates taken from the image. The idea here is that alignment's cheap
      form: word by word, by extent.
    - The snippet is rendered at SNIP_DPI 600. At 300 dpi, the cut at 128 closed 10 pt CM's e and a. On US6100897A
      p18, 423 of MathPix's 624 holes were page 1 / rendered 0, nearly all e. The page stays at 300 dpi: rendering
      it at 600 helped the 290 ppi scan (0.0498) but hurt the 243 and 150 ppi ones (alex1 0.2141).
    - A line is mapped word by word when it has as many rendered words as page words (gap 0.35 of the median
      height), and as a whole line otherwise.
    - Face commands are dropped (`unface`): a scan tells no font. lib:fe56cd934435 p56: Gemma4's correct
      \textit caption gave 43 holes, against 16 for MathPix's roman reading of it.
    - Results. MathPix, whose text is the reference, from 0.3093 / 0.3771 / 0.4035 to 0.1147 / 0.1436 / 0.1837,
      below half of each.
      - Column order stays on US61 and alex1.
      - On fe56, Gemma4 goes from first to last (0.1603), because it reads the running head and the folio as one
        line. The old floor hid that.
      - Perturbed MathPix readings on 13 pages: 5 % of words dropped scores worse on all 13 (the old route missed
        1511 p2709); 5 % of letters swapped scores worse on 12, and 1511 p2709 ties.
    - Still wrong: a born CM page through this route gets holes findings where its own 300 dpi raster closes an eye
      (lib:008d43e5db48 p272 0.0356 -> 0.1810). Born rows use the glyph route and are untouched.
  - **changed 2026-11-28 (board lib:d68e0271bd4d p334): `\textsl` in OT1 on a CM slanted page.** A page with
    CMSL, CMBXSL, CMSLTT or CMSSI gets `OT1_SL`, as CMTT pages get `OT1_TT`: cmsl8 for CMSL8 at 7 pt, where T1 set
    cm-super's SFSL0700. pdfdrill-51's \textsl reading of p334: glyph 3 -> 1 (L18's C and M pair), residual
    0.0021 -> 0.0007. Board, 49 jobs: byte-identical (no board reading has \textsl).
  - **changed 2026-11-28 (board 113 lib:3fe71b4ef018 p328): the page's maths sizes apply, also on MathTime; holes
    tell letters apart only.**
    - `math_sizes` named its `\DeclareMathSizes` `{10}` (round to 2 places) while the line is set at
      `\fontsize{10.0004}`. LaTeX finds the declaration by that name, so it never applied on a size that does not
      snap. The name is now the line's (%.4f of the glyphs' own size, not of its rounding).
    - On a MathTime page (mathptmx stands in: 7.4 / 6 pt under 10) the glyphs within T/2 of a MathTime glyph vote
      for the script size too (`mathtime_scripts`): MathTime sets scripts in Times. p328: 7 / 5 pt.
    - `glyph_flag`: another number of holes flags a pair only when its two characters differ. p328 L20's e of
      alpha_e is xor 1 px on its own, its eye open on the page and closed in Nimbus.
    - p328, three columns: ours glyph 3 -> 0 (L10's and L17's superscript 2, L20's e), MathPix 35 -> 32,
      Gemma4 7 -> 4; the same three pairs each time. lib:c57ac038ae5f p293 (now 7.6 / 6 pt): ours glyph 5 -> 2,
      MathPix 16 -> 15 (Times script digits). Board, 49 jobs: 6 differ (3fe7, c57a, 6d90 p174 with equal counts).
  - **changed 2026-11-27 (audit A17 follow-up): repair() and twins() take a best matching too.**
    - repair(): most pairs, then the least position difference.
    - twins(): exactly the character's pair count (best_matching's `limit`), then the least total distance.
    - Both were greedy, nearest first. Failing tests before the change: repair()'s 2×2 case (1 pair of 2), and
      twins() longer than the exhaustive optimum on random stacks (2,787 of 20,000).
    - Board, 49 jobs: every count and every line identical; 9 jobs print their lines in another order.
  - **changed 2026-11-27 (audit A17): coincident() is a best matching, not greedy.** The admissible pairs (same
    character, IoU ≥ 0.5) get the most pairs, then the largest total IoU. `best_matching` is successive shortest paths
    with Bellman-Ford, costs −(1000 + IoU). Nodes are numbered canonically, so the leftovers' order cannot change the
    result.
    - The auditor's 2×2 case (.667 / .538 / .667 / .176): 2 pairs, where greedy found 1.
    - Tested against brute force on 200 random graphs; the greedy mutant fails.
    - Board, 49 jobs: counts identical; one line order on 0864 p4 Gemma4.
  - **changed 2026-11-27 (J11):**
    - (a) The setter sees a line's page glyphs with 8 px of slack in x as in y. A ligature the page joins at the very
      start of a line had its origin 0.8 px left of a reading's tight box, so the setter set f and i apart. Both were
      flagged (lib:69bc5c71b881 p16 L34 f_i).
    - (b) `coincident`: a last pass over each line's leftovers pairs a page glyph and a rendered glyph of the same
      character whose quads, carried by the line's offset, overlap by ≥ 50 % of their union (lib:3fe71b4ef018 p328
      L20's 2, left behind by crosswise pairing).
    - Board: 69bc p16 ours glyph 6 → 4; new same-place pairs on 3fe7 p328 MathPix (2, M), 0864 p4 ours (E) and
      Gemma4 (i, a), 1805 p3 ours (r).
    - coincident's call in judge is held by the board rows only (unit test on the function).
  - **changed 2026-11-27 (J10 follow-up): a rendered glyph's own ink may poke 2 px out of its quad (OWN_PAD).** On
    the J10 path, glyph_piece and the dash rule widen the reading's own glyph quads by 2 px (was 1). Measured on 0864
    p4 L168 (board102): a rotated label set upright, its small-caps R and E top strokes 1.25 px out, its minus 1.11.
    These were invented rules in ours and Gemma4 (+4 each).
    - Tried and dropped: touch 0 for the overline test. On the rendered side touch is measured against the page
      partners' quads, and it lost 3fe7 p328 ours' two real Q-bars.
    - The constant is unit-tested; its use in rule_ink is held only by the board row (a synthetic rotated label
      does not overhang).
  - **changed 2026-11-27 (J10): the rendered side keeps rules by the page side's own test.** A rendered rule went
    through over_maths (a maths-font glyph, or one with a maths-font partner, under it in x), while page rules went
    through page_rules. So a reading's bars over text digits could never pair: 1511.08771 p2709, a reading drawing 6
    overlines scored 8 missing. Now page_rules runs on the rendered side with the reading's glyphs; a glyph whose
    page partner is maths-font counts as maths, as before. Ink inside a rendered dash's own quad (DASHES) is that
    glyph's: a misplaced minus or hyphen was counted again as an invented rule, which before had passed over_maths
    or would have passed now (c9da p68 MathPix's superscript hyphen, 1a36 p154 ours' three minus signs).
    - Gate: the pdfdrill-bd 1511 reading goes 8 missing → 2 (the two primed numbers it writes without a bar), 0 invented.
  - **changed 2026-11-27 (J9): the page's rules come from the page, not from the reading.** Before, a page rule was
    looked for only in the reading's formula lines, inside that reading's line box. So rules_a differed between a
    page's columns on 5 of the 49 board jobs (2103.01507 p118: MathPix 0, ours 26), and a reading that typed a formula
    as text was not charged for its rules. Now:
    - Once per page (glyph route), the rule-like ink no page glyph quad covers is found over the whole page.
      `page_rules` keeps the components free of glyph ink that are maths by the page alone:
      - a maths-font glyph within 1.5 of its heights above or below;
      - glyphs above and below within 1.5 heights, one side spanning ≥ 50 % (a fraction in a text face);
      - glyphs within half their height spanning ≥ 80 % (an overline or underline on text letters).
    - `table_rules` drops rules ≥ 300 px that share their x span with two or more others, or with one unless the
      pair's sides are inked (a \boxed frame).
    - Each page rule goes to a line by `rule_owner`. One that no formula line of the reading judges is missing; one
      explained as an accent measured on ink counts in rules_a, not as missing.
    - rules_a is equal across columns on all 49 board jobs. The render route is unchanged.
  - **changed 2026-11-27 (J7): a ligature the page breaks is broken in the setting.** Per text line, the page's
    f pairs (f + f/i/l, in page order) are ligature glyphs or two glyphs. The reading's f pairs in text mode (not
    maths, not a command name, not a label/ref/URL argument) are matched in order, and those the page drew as two
    glyphs are set as f{}l. With no page ligature in the line, all are broken; with a count mismatch, the line is
    left as it is.
    - lib:3c16fac66fdd p370 (Auf|lage): ours glyph 10 → 3, MathPix 7 → 0.
    - On pages that draw f pairs as two glyphs (1805 p3, 3fe7 p328, d68e p334, RE4B p559), only b_no_glyph moves.
  - **changed 2026-11-27 (J8): Helvetica Neue condensed is unsettable.** TeX's only condensed Helvetica is URW's
    Narrow (regular, bold), and it is not metric-compatible: digits 456 against the page's 480/1000, bold I 228
    against 258. lib:44e3840fd17e p378's head: ours glyph 8 → 0, unmeasurable 0 → 8.
  - **changed 2026-11-27 (J5): a closed frame is its top and bottom edges**, on both sides, in `inkcmp rules` and
    its Python reference (judge.frame_edges) alike. A \boxed display or \fbox rendered as one connected rectangle
    was dropped whole by rule_like, while the page often draws four separate rules. A frame is at least 40 × 30 px
    (it encloses at least a character), with top and bottom bands of 1–6 rows at ≥ 90 % of its width and left and
    right columns inked on ≥ 90 % of its rows.
    - Measured: c57a p293's (13.9) with pdfdrill-bd's faithful \boxed reading goes from 2 rules missing to 0.
    - The 49 board jobs are byte-identical to 47326fc. Without the size floor, a 16 px glyph remnant on lib:5a5c76391c9c
      p4 had passed as a frame.
  - **changed 2026-12-12 (eqlists, 2 multi-row T1 records): a rule one side's raster does not take for a rule.**
    Each side is classified on its own raster, and rule_like's limits (and page_rules' maths test) can fall on either
    side of a part of a pixel. `inkcmp rules` and its Python reference therefore report strokes (at least 6 px long,
    2x as long as thick, at most 8 px thick); rule_like still decides what is a rule. A rule is neither missing nor
    invented where the other side has that very stroke free of glyph ink (judge.same_stroke: both ends and the middle
    height within 2 px, the thickness within 1). This can only remove rule findings; rules_a does not change.
    - A rendered bar already counted as a rule is no such witness for a page bar (c50cd02): one bar of a reading
      answered for two equally long bars of the page, a false exact. Against the line above this can only add findings.
  - **changed 2026-12-12 (eqlists, arxiv.2006.07859): an older newtxmath[libertine] page.** Its \ell is set from rtxmi
    (judge.ELL_RTXMI), its \mathcal from CMSY at omscmsy.fd's own sizes (CMSY_FIXED), and a tx/newtx maths face is
    never taken for the page's own text face (TX_MATHS) (a75b5cc).
  - **changed 2026-12-12 (planted errors on T1 records): which names confirm the page's letter.** A pair of two
    different characters is held to TWIN_THRESHOLD only where the page glyph's name gives the page's character. Now
    such a name is also a maths font's u1D456 (the letter i), and TeX's own lscript, epsilon1, phi1, rho1, pi1, kappa1,
    planckover2pi1, Rfractur, Ifractur where the page's character agrees (judge.TEX_LETTERS). Before, v_I for v_i,
    c for \epsilon and h for \hbar could read exact. \hbar's bar is thinner than two pixels and has no solid block:
    \hbar/h is a THIN_TWINS pair, as comma/period.
    - `letters_unnamed` (JUDGE1, and a rects.out.tsv column before tex_errors) counts the paired page letters no name
      confirms: ligatures, numbered names, most Type 3 fonts. 0 says the stricter limit held for every letter of the
      record, not that every thin difference is seen.
  - **changed 2026-12-13 (eqlists, 267 exact T1 records on pages with a drawing): drawn horizontal arrows are compared.**
    An arrow a page draws as a path (tikz-cd, Xy-pic) was compared with nothing: arxiv.2002.06055 p42 read exact with
    its arrow reversed or gone, and a correct \to was an unpaired glyph there. judge.drawn_arrows finds them on each side
    alone: a stroked horizontal line with a tip at one end; its kind is plain, dashed, tail or two tips.
    - One arrow answers for one: the same way and kind, at the same place among the paired glyphs (same_place). An arrow
      glyph of the reading (\to, \longrightarrow) answers a plain drawn one. Length and tip design are not compared.
    - A drawn arrow without its partner is `R missing` or `R invented` with a last field `arrow`, and counts in
      rules_missing/rules_invented; each page arrow adds 1 to rules_a.
    - JUDGE1: `arrows_a`, `arrows_b`, `arrows_drawn` (reading glyphs paired with drawn arrows), `drawn_other_a`,
      `drawn_other_b` (paths compared with nothing: diagonals, curves, vertical arrows, frames).
    - rects.out.tsv: `drawn` = "arrows P/R other P/R" (page/reading), after letters_unnamed. A residual of 0 covers the
      whole drawing only where `other` is 0/0 or the cell is empty.
  - **changed 2026-12-13 (1059e10's gate): one glyph for two macros.** mathptmx draws \epsilon and \varepsilon with one
    glyph, \rho and \varrho with another. Where the page prints U+03F5 (or U+03F1) and the reading's line holds \epsilon
    (or \varrho), that pair keeps THRESHOLD (judge.one_symbol). A line that holds both macros cannot show a swap.
  - **changed 2026-12-13 (eqlists, arxiv.2002.06055 p124): a formula whose base letters are nameless Type 3.** Such a
    font states no size, so the line took its scripts' size. Where no smaller glyph stands on a nameless glyph's
    baseline and one directly follows it, raised or lowered, the line takes the page's commonest size (judge.line_size).
  - **changed 2026-12-13 (held-out 1411.5002 p52): a combining mark stands where the page draws it** (\vec's arrow,
    \not's stroke). mutool's stext puts it at the end of the glyph before it, which can be another line
    (judge.marks_home, both sides). Where stext and trace count a mark differently, it stays.
  - **changed 2026-12-13 (eqlists): `exclude`, the 15th column of a --rects row:** boxes "x0,y0,x1,y1;..." in pt, each
    may end in ":paired": page glyphs with their centre in a box are in no count and no denominator (a printed equation
    number the reading leaves out). The reading's own \tag goes too only where it says the same. Any other text: ERROR.
    - judge.out: `X L<i> A <char> <box>` and `X L<i> B <\tag{..}>`; JUDGE1 `excluded`.
    - rects.out.tsv: `excluded`, after `drawn` and before tex_errors. No box, nothing left out.
  - **changed 2026-12-13 (held-out lib:45f88c7592a6 p159): the kinds of a drawn arrow.** Double, two-headed and plain
    arrows were one kind, a hook and a \mapsto bar another, so one read for the other was exact. The kind now joins with
    "+": dashed, double (a white line drawn over the black one), heads (a second tip), both (a tip at each end), and at
    the tail bar, hook, hook' or tail (any other). Two arrows are alike only where all of it is the same.
    - \Rightarrow and \Longrightarrow answer a drawn double arrow, \twoheadrightarrow a two-headed one. A hook or
      \mapsto set as glyphs does not answer a drawn one: both sides are findings (known gap).
    - The path of a "tail" also counts in drawn_other_a/_b: one such end is not told from another.
  - **changed 2026-12-13 (board 1511.08771 p2709, held-out lib:f0f0b38843de p2): a rendered bar moves with its own row.**
    The rows of a rendered display are told apart first (`snippet_rows`), and the bar's baseline is looked for in its own
    row only. Told by x alone, an overline took the offset of the row with the most glyphs and came out 16 px high.
    Where fences are the only glyphs beside a nested bar, they are no row: it goes with the glyphs outside every bar.
  - **changed 2026-12-13: a dead tool is no answer.** Where an external tool is killed by a signal or does not start,
    the page's judge.out is `ERROR <tool> <cause>` and `STATUS NOT_JUDGED <tool> <cause>`, with no JUDGE1; --batch counts
    `not_judged`, a --rects row is ERROR, a single run exits 3. An exit code a tool chose itself stays an answer.
    Before, 51 fontforge calls that could not load a library left eight page-columns at STATUS OK.
  - **changed 2026-12-13 (eqlists t-498aaef25ecbb8d5, arxiv.2409.02789v2 p3): a mark goes where its base goes.** The
    stroke of a \not (U+0338) belongs to the line of the sign it strikes, not to the glyph under it. An accent's base is
    looked for among all glyphs of the page: if the base is in no judged line, neither is the accent, also where its own
    centre is in the box. The stroke of "i \neq j" in the text over a display was an unpaired glyph of the display.
  - **changed 2026-12-13 (eqlists, arxiv.2004.05631v1 p89): a fraction bar goes with the row it is the axis of**
    (`level_row`). Within its row of the display a top-level bar took the offset of the commonest glyph height, and in
    "= 1/4 [2 1; 1 2]" the two brackets outvoted the =: a right bar stood 17 px high, missing and invented. Now the
    longest row whose baseline lies a quarter of its em under the bar (6 % room, no script); without one the
    commonest. A row of big fences alone, whose origin is no baseline, counts only where nothing else does.
  - **changed 2026-12-13 (coordinator): the drawn strokes of a formula line are compared** (`stroke_findings`), page
    against reading: boxes, array bars, vertical and bent arrows, and the bars the raster comparison never took for
    rules. Before, a formula read exact without them. JUDGE1 gains `strokes_missing`, `strokes_invented` and `strokes_a`,
    judge.out the lines `K L<i> missing|invented x0 y0 x1 y1` (400 grid, a frame's box); `line_verdicts` says ink.
    - strokes_a: the page strokes asked for that no other count holds, so without bars in rules_a, without accents and
      bars on ink, a frame as one. residual = (... + strokes_missing + strokes_invented) / (page glyphs + rules_a +
      strokes_a). rects.out.tsv has the three after `excluded`, before tex_errors.
    - From the drawing commands (`mutool trace`), not from ink. Not a stroke: a white path that lies on no dark filled
      area, a filled shape, less than 3 pt (2 to 3 pt: not asked for, but there
      when the other side asks: a \_ is 2.99 pt set, 3.12 on a page), what its clip cuts off (`visible`), a horizontal arrow's shaft
      and what stands at its ends up to 7 pt (its head, a \mapsto's bar). An arrow reported as one adds no stroke.
    - Whose: the formula line's whose box it lies in or within 4 pt of, and the frame round it (8 pt). Not a table's
      rule or a figure's axis that runs on beyond, nor a rule of another line.
      Those are not missing here, but a reading's stroke that stands on one is not invented either.
    - By covered length, both ways, not by number: 2 pt of a stroke (half of a short one) that no stroke of the other
      side runs along within 1.3 pt is a finding. 2.5 pt at each end are not asked (an arrow's tip), of a horizontal
      bar 1 pt. The 84 right T1 readings with such strokes (10 documents) all stay within it.
    - Placed by the nearest paired glyphs: 4 of them, the one left or the one right of it; a bar's ends by the outermost
      glyphs over and under it, a whole bar also by the nearest glyph over and the nearest under it. It has one of
      these places and covers one bar of the page: bars are matched, as many as go (`settled`); pieces of one need none.
    - One difference is one finding: a bar paired with a \bar accent is left out; one the raster rules know on that line
      is asked for its length alone; one whose glyphs are findings (\frac for \tfrac, a root's larger
      sign) adds nothing; a frame is one object with 8 pt of room a side (\fboxsep, \arraycolsep).
    - A glyph difference that does not count must not excuse anything. Only a glyph finding that counts in the residual
      lets a bar be left out, not a style difference nor a letter in a face TeX cannot set: beside one, a fraction bar
      10 pt too long read exact (arxiv.2006.07859 p1).
    - Known limit: beside a glyph finding that does count, a bar of another length or height adds nothing, also where it
      is a second fault. The line is not exact, but its findings are too few. Of 85 fraction bars made 10 pt too long,
      71 get a finding of their own; 14 do not, all on lines with other findings, 2 of them by the `adrift` rule below.
      (43 of 85 before 2026-12-13's rule for glyph differences that do not count, 73 before `adrift`.)
    - Let through: a stroke shifted less than 1.3 pt, a frame less than 8; a short end, 2.5 pt at an upright plus 2; a
      bar up to 3.5 pt shorter at one end or 5 pt in all (2.5 pt in the middle of 5.8 reads exact); a
      bar at a wrong height that the raster rules accept; strokes of text lines; the shape of a tip or a bend between
      its ends; line width, dashes, colour; a frame more than 8 pt outside its formula; a
      stroke typed in one line that the page has in another line over the same place.
    - Parts of a figure that a reading calls a formula are findings like any other.
    - Not judged: a stroke in a line where more than half of the paired glyphs are findings, if the 4 paired glyphs
      nearest to it are moved differently, by more than 1.3 pt (`adrift`). Nothing says where it belongs. Such a line has
      its glyph findings (held-out lib:a9647f8e368f p267, lib:53c1befd6df2 p231, lib:b5bb54d3f554 p163: 6 false findings).
    - Evidence: the 84 right readings the limits were set on and the plants. Of the 1,791 right T1 readings from 215
      documents not used for the rules, all exact, only 37 (28 documents) have a page stroke that the strokes alone ask for.
  - **changed 2026-12-14 (coordinator): the judge runs only its own tree's program.** `inkcmp sources` prints the checksum
    of c/*/*.c, c/*/*.h and gd3.pin it was built from. `inkcmp-judge` compares it with its tree before any page: exit 4 and
    no output on a mismatch; a library caller gets `judge.OldProgram`. `make` builds again where the checksum differs,
    whatever the file dates say. Cause: a copied build/ kept a program of 12-01 whose rule strokes began at 8 px, not 6.
  - **changed 2026-12-14 (coordinator): a page font without a space glyph gets a word space.** A PDF made by TeX embeds
    none, and afm2tfm took the glyph at code 32 (held-out lib:8ca48a6a4709 p130: ffi, 0.827 em for 0.25) or half an em, so
    the first letter after each space of a display's \text was a spacing finding. The width comes from TeX Live's AFM of
    the same font. Where it has none: a typewriter's commonest width, else 0.278 em (sans), 0.333 (Computer Modern by name) or 0.25, and a line
    `# word space of <font> guessed: <em> em, <why>` follows the `# page` header. A font's own space is kept.
  - **changed 2026-12-14 (coordinator): a formula's digits and plain parentheses are set in the page's text face where the
    page prints them in it.** They came from the maths font, and each right one was a glyph finding (held-out
    fncom-16-1078150 p3, MinionPro: 70 digits of ours and of MathPix). The page's line decides, for every reading alike:
    more than half of its digits in one upright regular own face, and none in a font that is not the page's own. Only
    characters that face has in the PDF; \left( and \mathbf, \mathit digits are as before. A wrong digit stays a glyph
    finding, a bold or italic one on either side a style finding.
  - **changed 2026-12-15: square brackets and each punctuation mark , . ; : ! ? / alike**, each decided on its own by the
    page's line (fncom p3 prints commas in MinionPro and the dots of \ldots in MathTime's italic), with plain TeX's maths
    class. fncom p3: [ ] were 20 glyph findings in each column, the maths commas (cmmi's) 34 style findings. \left[ is as
    before (MathPix's L73 there: still a finding, the print has plain brackets). A wrong mark (; for , or ( for [) stays a
    glyph finding, a lost comma an unpaired glyph.
  - **changed 2026-12-15 (coordinator, optical size): a text line in a Computer Modern design the page prints at a
    size where LaTeX would take another design (CMR12 at 7.06 pt, CMSS17 at 8.39: a figure set in CM and scaled) is
    set in the page's design, scaled; its \\textsf (\\textrm, \\texttt) stays in it.** OT1 sets the CM font itself, T1
    its EC twin. Formula lines are not changed. Held-out lib:5eaca668d00e p12, ours: 364 glyph findings -> 165 (CMR12
    114 -> 41, CMSS17 159 -> 42, CMSS12 52 -> 43); what remains is ours' misread legend ("3-T r - eg Cliffor ulard")
    and formula lines. MathPix's column there is unchanged (14).
  - **changed 2026-12-15 (coordinator, row matching): in a formula line both sides cut into the same number (>= 2)
    of printed rows, a pair that joins a page glyph of one row and a rendered glyph of another is placed against
    the pairs that keep their rows (`row_placed`), a misplaced glyph finding over PLACE.** The x order pairs a block
    the reading set on another row, x unchanged, with its twins there, and `placed` (its nearest pairs moved with it)
    read 0. Plants on 40 exact aligned displays of eqlists' judged records: 10 of 110 wrong readings exact before
    (a left side set on the next row, two rows swapped), 1 after (its ink the page's); 38 of 38 right readings exact
    before and after, and 116 of 120 more right displays before and after, no residual changed. Gate (all columns of
    board173j, heldout173j, heldout2-173j, 334): sigma26-090 p28 ours glyph 8 -> 14 (F_{Gamma,b}(x) raised into a
    \binom's top row), BH1 p113 MathPix 963 -> 965; nothing else.
  - **changed 2026-12-16 (coordinator, script size): a formula line size neither the page's own maths sizes
    (`math_sizes`) nor LaTeX's table names gets its own \DeclareMathSizes where its lines on the page hold at least LINE_SCRIPT_VOTES (5)
    raised or lowered glyphs of one size (`line_math_sizes`), at a ratio LaTeX's table and packages give (0.667 to
    0.833).** Its scriptscript size likewise from 3, else the page's
    own scriptscript share of its script size, else its maths package's. A display the author scaled is set at its
    printed size, which no declaration named, so its scripts took the package's ratio (eqlists' S kind,
    arxiv.2010.00989 p5: an 11 pt page's scripts at 0.731 of a 9.6 bp display, set at 0.70). 5 votes: on eqlists' S
    kind (90 rectangles with 12 or more scripts), the commonest of 5 agreed with the commonest of all within 1% in
    0.969 of draws. The page-wide ratio for every undeclared size was tried first and failed its gate (scaled tables
    keep their own size's ratio: 2024.emnlp-main.153 p6 +15; lib:cf848287cc59 p282 +28).
  - **changed 2026-12-16 (coordinator, script face): a page that draws its script capitals in one face other than
    CMSY (rsfs, rsfso, Euler Script, STIX script, or its own program) and none in CMSY has a reading's \mathcal set
    in that face, as its \mathscr already was (`script_preamble`, `own_script`).** A reader cannot know which alphabet
    command the author named (arxiv.2103.01507's \mathstscr, the PDF's STIXMathScript-Regular; read as \mathcal{F},
    T1 0.35 to 0.59 on the F's shape alone). \mathscr follows a page's sole STIX script too (LS1 declared as
    rects.packages declares it). A page with capitals in CMSY as well prints two alphabets: its \mathcal stays CMSY's,
    and so does a page with two script faces. Reach counted first: T1 rows on pages with one script face and no CMSY
    capitals, 219 on 56 pages of 7 documents; board EUSM10, 28 glyph findings on 4 pages.
  - **changed 2026-12-16 (coordinator, italic context): a formula's \text and \mbox are set italic where the page
    shows an italic text context, as LaTeX sets them in a theorem body (`italic_context`).** The page decides: the
    line's own text-face letters are mostly italic (maths italic does not count), and for a display the nearest text
    line above it is too; a heading, caption or other line kind above ends the search. \mathrm and \textnormal stay
    upright, as in LaTeX, and a reading's upright prose in a theorem body stays the reading's finding (3,116 such
    findings on the board, almost all MathPix). Reach counted first: board at most 116 glyph and style findings on
    21 lines in 14 columns; eqlists' T1, 65 unplaced rectangles, 486 letters.
  - **changed 2026-12-16 (coordinator, script size 1b): a page whose maths sizes nothing declares (`math_sizes`
    empty: a Word or Times page) has its scripts measured at every formula line size, table sizes included, down to
    MathType's 0.58 (`line_math_sizes`).** What TeX sets anyway is now read from its own table (`tex_script_sizes`:
    LaTeX's, mathptmx's, mathpazo's rows at their sizes, else the default ratios) rather than from the default ratio
    alone, and nothing is declared where the measurement equals it; a scriptscript size without votes keeps that
    row's share. A script stands off its base by 0.1 to 0.7 of the line size (TeX's least subscript drop is 0.15,
    its largest numerator shift 0.677): a smaller line below the region is no script, nor are the glyphs of a line
    whose base glyphs share no baseline (a turned label). Board: lib:4333fb33b38b p51 MathPix 76 -> 54 and ours
    38 -> 21 (0.70 under mathptmx's 0.74), lib:2ffb2566c9f4 p78 45 -> 32 and 75 -> 59 (MathType's 0.58).
  - **changed 2026-12-16 (coordinator, Symbol operators): an operator (+ = − ( ) × ±) a page draws in upright Symbol
    more often than in any other font is set from Symbol (psy), in its maths class; ( ) as delimiters that keep CMEX's
    big forms (`symbol_operators`).** Word's MathType sets them so, where LaTeX's are CM's. Reach counted first: 68
    glyph and style findings on 5 board pages, 37 of them on lib:2ffb2566c9f4 p78.
  - **changed 2026-12-16 (coordinator, scanned pages): on a page that draws no text of its own (characters only in
    an invisible layer over an image, `no_drawn_text`), a glyph finding with the page's own character is undecided by
    ink: JUDGE1 `undecided_ink` (new field, present where non-zero), G kind u, out of `glyph` and so out of the
    residual.** Another character stays a glyph finding, a style finding stays one, and a born page is judged as
    before. A scan's ink against a re-render in another design cannot tell a right reading from a wrong one: 20,091
    same-character findings on 9 board pages, the three readings alike. Two ink tests were tried first and missed the
    gate (right readings flagged < 5 %, e->c caught >= 95 % on BH1 p299, BH2 p201): page-own nearest templates
    (19 % / 9 % flagged) and label-free clustering (2-5 % flagged, e->c 62-83 % caught). Scans stay measured by
    CER and formulas.
  - **changed 2026-12-16 (coordinator, rule 4: script size 1b regression): a glyph set at the design size its font's
    name carries (CMSS8 at 8 pt, MnSymbol6 at 6) does not vote for a line's script size (`at_design_size`).** TeX
    takes the nearest such font for a size none has, so its size says which fonts exist: on arxiv.2002.06055,
    mathpazo's 7.6 pt scripts were outvoted 8 to 2 by \mathsf's cmss8, 1b declared 8 pt, and eqlists-26's 15 T1
    records went from exact on a375f15 to 193 glyph findings on 5fd1714.
  - **changed 2026-12-18 (coordinator, outside Chats-5 p4).** On a unicode-math page whose operator names are set
    in its text face (`OPNAMES`), \\mathrm is set in that face too, as unicode-math sets it in the main font: a
    reading's \\mathrm letters were set in Latin Modern against the page's DejaVuSerif. `otf_maths` reads the text
    size from the text's glyphs, at their median near the commonest: on a page of displays the maths font's one size
    outnumbered any one text size, the two read as equal, and the formulas were set in CM's optical sizes; and
    `math_sizes` declares the OpenType maths sizes for that text size, not for its own body size, which was the maths
    size there and named no text line (outside Chats-5 p7, MathPix: flagged 202 -> 62, k 33 -> 0 findings; p4: 127 ->
    125). Latin Modern's 10 pt designs at 13.19 pt draw LatinModernMath's =, 1, k and script n to 0-1 px at 400 dpi.
  - **changed 2026-12-22 (coordinator: the size vote; maths above the text).** A page's maths stands above its
    text (`maths_over_text`, \DeclareMathSizes{9.5}{10}) only where at least 3 glyphs of its other maths fonts
    (CMSY, CMEX, ...) stand at the raised size with its CMMI letters: raised letters alone are a figure's (outside
    arxiv.2104.05122 p11 and p12: a card picture's A, K, Q, J in CMMI12 at 11.36 bp, no CMSY with them; the 9.96 bp
    lines were set at 11.36, ratio 1.14 -> 1.00, glyph 28 -> 12, 17 -> 13, 18 -> 14). Of 468 outside pages it
    fired on 8; the 6 others held 16 to 72 such glyphs and keep it.
  - **changed 2026-12-22 (coordinator: the size vote; mathptmx's big operators).** An upright Symbol font's
    (StandardSymL, Symbol, SymbolMT) \sum, \prod and \coprod cast no size vote, as PazoMath's do on a mathpazo
    page: mathptmx's OMX font draws the display operators from Symbol at 1.44 times the line's size (outside
    arxiv.1206.0238 p2: two \sum at 14.35 bp beside Times at 9.96, the line set at 14.35, ratio 1.44 -> 1.00, glyph
    18 -> 0 and 18 -> 1; arxiv.1801.06136 p5: 18 -> 12). Of 932 outside rectangles these 3 hold such glyphs.
  - **changed 2026-12-22 (coordinator: the size vote; a big operator's limit).** A maths letter just after a glyph
    of an extension font (CMEX, txexs, ...) and smaller than it is a limit, a script, and its size is no smaller
    block's base size though a prime is raised off it: ca63ff7 had taken it for one (eqlists T1 arxiv.2210.07763
    p5, \sum_{cls' \in CLS} under txexs at 7.27 bp: nothing declared, newtxmath's 6.6 pt set the limits, glyph 0 ->
    11; back to 0, 7.3 pt scripts declared as before ca63ff7).
  - **changed 2026-12-22 (coordinator: the size vote; a \scriptstyle formula).** A formula whose TeX opens with
    \scriptstyle, measured at the script size LaTeX sets under the page's text size, is set at the text size, so
    its \scriptstyle shrinks it once, as on the page (outside arxiv.1704.03940 p5, 11 pt: set at 8 pt and shrunk to
    6, ratio 0.750 -> 1.000, glyph 36 -> 0). Of 932 outside rectangles it is the one whose reading opens so.
  - **changed 2026-12-22 (coordinator: the size vote; LaTeX's picture fonts).** LINE10, LINEW10, LCIRCLE10 and
    LCIRCLEW10 cast no size vote: a \cancel stroke's LINE10 glyph on the scripts' baseline hid that they stand off
    the base, and the line was set at its scripts' size (outside arxiv.2010.14265 p11: ratio 0.714 -> 1.000, glyph
    48 -> 0). Over 932 outside rectangles 2 hold such glyphs; that one is the only line whose size changes.
  - **changed 2026-12-22 (coordinator: the size vote; a 9 pt page's size switches).** On a page whose body text
    is 9 pt the reading's \tiny ... \Huge are extsizes' size9.clo's (\small 8 pt, not the judge's 10 pt class's 9):
    outside arxiv.1705.02667 p4 (sig-alternate), a \small display of CMMI8 at 7.97 bp was set at 9, ratio 1.125 ->
    1.000, two rectangles glyph 95 -> 9. Over 124 outside rectangles on 41 such pages: 5 fell, 119 same, none rose.
  - **changed 2026-12-22 (coordinator: the size vote; a smaller block's base size).** Where a page's script size
    falls to its unraised maths letters (math_sizes), a size none of whose letters is raised, and off whose letters
    scripts are raised, does not vote: it is a smaller block's base size. Outside arxiv.2109.04432 p5: a \small
    display's CMMI9 declared 9 pt scripts under 10 pt, and a 10 pt display's labels were set at 9 (ratio 1.286 ->
    1.000; five rectangles glyph 116 -> 0); arxiv.1904.00084 p15 (9 pt declared, five rectangles 108 -> 0),
    arxiv.1705.09391 p13 (8.42 -> 7.3 under 9 pt, 5 -> 4), arxiv.2104.05122 p4 (9.5 -> 7.4). Over 464 outside pages
    4 change their declaration; their 14 rectangles: 12 fell, 2 same, none rose.
  - **changed 2026-12-22 (coordinator: the size vote; MSAM's arrows).** MSAM and EUEX cast no size vote again, and
    of MSBM only its letters vote, never its relations: from 3f581eb on, two MSAM10 \leftrightsquigarrow at 10.38 bp
    beside text at 9.96 set a display at 10.38 (outside arxiv.2004.05631v1 p25: ratio 1.042 -> 1.000, glyph 13 -> 0).
    Over 932 outside rectangles no line's size is predicted to change.
  - **changed 2026-12-22 (coordinator: the size vote; a reading's own size switches).** On a page whose body text is
    11 or 12 pt the reading's \tiny ... \Huge are its class's (CLASS_SIZES, size11.clo and size12.clo; \normalsize
    stays the judge's line size), and a formula line whose TeX switches to a larger size (LARGER) is set at its
    commonest size, its larger glyphs no base above scripts. Outside arxiv.2309.13736 p6: \text{\large 0} at 14.35
    bp in a matrix of 11.96 bp digits had set the line at 14.4 and its \small at 9 pt: ratio 0.75 -> 0.91 (the
    reading's \small, which the page does not show), glyph 44 -> 38. The judged reading and each peer reading the
    setter sets size their lines by one rule (reading_line_size). Nothing measured changes.
  - **changed 2026-12-21 (coordinator: the size vote; mathpazo's big operators).** On a mathpazo page PazoMath's
    \sum, \prod and \coprod cast no size vote (PAZO_BIG): mathpazo's OMX font zplmr7v draws its display operators from
    PazoMath at FONTAT 1.4, so they stand 1.4 times their line's size. Outside arxiv.2004.05631v1 p85 and p44: lines
    set at 13.948 for the page's 9.963 (ratio 1.40).
  - **changed 2026-12-21 (coordinator: the size vote).** Only the faces whose size does not follow the text stay out
    of a line's size vote (SIZEVOTE_SKIP): CMEX, Latin Modern's LMMathExtension10, OpenType maths. Euler and MSBM/MSAM
    vote, and a lone Euler or MSBM base holds the line's size as a CMMI base does (MATHBASE). Outside arxiv.2408.11646
    p75-p81 (\sum at script size, out-voted by its 9.96 bp extension glyphs: ratio 1.40 -> 0.98) and arxiv.1407.4737
    (Euler letters at 10.91 set at their CMSY8 scripts' 7.97: 0.73 -> 1.00). Predicted over eqlists' 932 open
    rectangles from the "# size" ratios: more than 3 % off with 10 or more pairs 62 -> 44, none made off.
  - **changed 2026-12-21 (pdfdrill-85 via the coordinator: \boldsymbol under mathptmx).** BOLD_MATHS_ITALIC is
    declared also where the page's bold italic is the Times TEXT face (style "bi", e.g. NimbusRomNo9L-MediItal), not
    only a maths face ("xbi"): \boldsymbol letters fell to Times-Italic there, a false bi>i style finding.
  - **changed 2026-12-21 (coordinator and eqlists: a raw quote on an OT1 page).** On a page that gets OT1_QUOTES
    (OT1 Computer Modern), a raw " in text mode (outside maths, or in a \text, \textrm, \textup, \textnormal or
    \mbox group inside it) prints cmr's closing quote (OT1 34), as the page's own TeX prints it; T1's is straight
    (outside arxiv.2603.05061 p3: \text{"="} printed ”=”, 2 glyph findings -> 0). A " in maths outside such a group
    (tikzcd's "label"), \char"B4's hex mark and the accent \" are unchanged (outside arxiv.2103.01507 p177 and
    arxiv.math-ph_0212032 p8 compile as before). Only where the page's raw " is cmr's: a page whose straight "
    (CMTT's, a CMMI10 ") outnumber the ” its CM text faces print keeps T1's straight one (outside arxiv.1301.1702 p7:
    16 quotes, arxiv.1407.3360 p9: 6, which the rewrite had made glyph findings).
  - **changed 2026-12-21 (coordinator: a reading's own scaled box; rendered size).** A `$` inside a display
    (`\resizebox{\textwidth}{!}{$...$}`) opens maths again: its `&` are its array's and are no longer escaped as
    text. A reading's `\textwidth` is the page's text width (the 1st to 99th percentile of its glyphs' left and
    right edges). A line holding `\resizebox` or `\scalebox` is set at the page's text size (its letters'
    commonest), for the box to scale once. Outside arxiv.1910.05241 p26, 7 rectangles of 10-column matrices: rendered
    size ratio 5.509 -> 1.009, glyph 149-168 -> 66-81 per rectangle.
  - **changed 2026-12-21 (coordinator: the rendered size of a line).** judge.out carries, per judged line, a comment
    line `# size L<i> <pairs> <page bp> <rendered bp> <ratio>`: the medians over the line's pairs of one character
    with a size on both sides, the ratio the median of each pair's own. No finding, no JUDGE1 count, no rects.out
    column: a `#` line, which board_run and eqlists' judge_fields pass over. It shows a line set at another size than
    the page prints it, which a finding shows only as ink (arxiv.2104.05122 p11: 33 pairs, 9.963 against 11.357,
    1.140; maths_over_text's page-wide maths size, open).
  - **changed 2026-12-21 (coordinator and eqlists: one glyph under two code points; fdsymbol).** A page whose
    symbols are fdsymbol's (FdSymbolA..F) is set with fdsymbol (MATHFAM): its | (U+2223) and \rangle are that
    package's designs. Outside arxiv.2104.05122: 4 of 5 rectangles better (p2 glyph 8 -> 3, 9 -> 5; p4 12 -> 10;
    p7 10 -> 7); p11 24 -> 28, because that rectangle is set at 11.357 pt against the page's 9.96 in both trees (a
    line-size fault of its own, open): CMSY's thin \rangle hid the size, the page's own design shows it.
  - **changed 2026-12-21 (coordinator and eqlists: one glyph under two code points).** The page's preamble
    (`font_preamble`): its letter count reads the text layer's character references (&#x45;) and counts a script
    letter (ℰ U+2130) as a letter of its font (kind "S"), so a page whose CMSY \mathcal E is written so has CMSY
    capitals; a newtxmath page with CMSY capitals and no RSFS takes CM_CAL after newtxmath (arxiv.2006.07859 p4-p7, 8
    glyph findings -> 0); bbold is loaded after newtxmath, which takes \mathbb back (arxiv.1910.03262, 2004.13117,
    2205.11390: \mathbb{1} drawn as msbm's ⊮, 7 -> 0).
  - **changed 2026-12-21 (coordinator and eqlists: a theorem body's \text set upright; italic context).** `italic_context`
    takes \textrm as \text (it keeps the shape); decides the line's own test by the page's shape of its \text words
    where it has two letters of them, the line's text-face share only where it has none (an upright \mathrm or
    \operatorname beside them no longer refuses it); and a rectangle judged alone takes the nearest page text line above
    with ABOVE_LINE_LETTERS (5) text-face letters (`italic_line_above`), not the band's majority. eqlists' 39 open
    rectangles: flagged letters 334 -> 75, exact 9 -> 23, none lost.
  - **changed 2026-12-21 (coordinator: pdfdrill-85's judge-side list; built-delimiter pieces).** A built delimiter's
    extender (⎜ ⎟ ⎢ ⎥ ⎪ ⎮, any font) stacked on a paired piece of its own delimiter on its side is that delimiter's
    (`stacked_pieces`, as a stacked bar's pieces are), counted in `bar_pieces_a` / `bar_pieces_b` and not unpaired:
    how many a delimiter takes is its font's and height's, not the reading's. Held-out lib:2ffb2566c9f4 p78 ours:
    a_unpaired 18 -> 2 (16 Symbol extenders beside TeX's top-and-bottom parentheses).
  - **changed 2026-12-21 (coordinator 1b4eec1c: maths glyphs flagged in both columns; own \mathrm).** A line whose
    upright letters are all in the page's own regular face (`own_maths`' "upright", by the same veto as its other
    kinds: one letter on the line in a font not the page's own and it stays LaTeX's) sets \mathrm from that face
    (\inkupright<k>, \DeclareMathAlphabet). Outside lib:a5bfafbb1e44 p7: 370 \mathrm{~W} / \mathrm{m}^{2} in
    CharisSIL, drawn in CMR: glyph 8 -> 1; p9 65 -> 54. `line_sizes_table` holds 2026-12-20's call site.
  - **changed 2026-12-20 (coordinator: fncom p5's same-character findings; own-route line sizes).** A page set in its
    own programs (FONT_UNMAPPED, admitted) gets `line_math_sizes` too, with `tex_table` False: a line size LaTeX's
    table names is declared from its own scripts all the same, and the script ratio accepted is the page's own
    declared one within `OWN_RATIO_TOL` (.02), not LaTeX's 0.667-0.833. Outside fncom-16-1078150 p5: an 8 pt display's
    scripts at 6.77 bp (0.85, as 7.6 under 9), set at LaTeX's 6: glyph 125 -> 105; p6 58 -> 4.
  - **changed 2026-12-20 (coordinator 1b4eec1c: maths glyphs flagged in both columns; own parentheses).** A line's
    ( ) or [ ] in MathTime's maths italic beside the own face's no longer keep the line's plain pair in the maths fonts
    (`own_maths`): those are a \left( ... \right), set by the delimiter code, which a \mathcode leaves alone; a plain
    ( is never the maths italic's. Alone they still do, and CM's or another maths font's pair still does (plain pairs:
    lib:a5bfafbb1e44 p8, lib:265db6b0a169 p110). Outside fncom-16-1078150 p4: f(x) in MinionPro beside \left([x]_I\right) in RMTMI, glyph 3 -> 1.
  - **changed 2026-12-20 (coordinator 1b4eec1c: maths glyphs flagged in both columns; Greek in the own face).** A
    formula line whose Greek the page prints upright in one of its own text faces (`own_maths`' "greek") has \alpha ..
    \omega and \Gamma .. \Omega set from that face's own program (`ownfont.greek_face`: the regular face under OML's
    Greek slots, only the glyphs it has; \phi and \varphi as mathptmx draws them). The page's text gives Greek as
    character references (&#x393;), and `own_maths` now reads them so. Held-out lib:265db6b0a169 p110: α and Γ in
    SourceSansPro-Regular, drawn in CMMI's italic and CMR, 15 glyph findings in each column.
  - **changed 2026-12-20 (coordinator 1b4eec1c: maths glyphs flagged in both columns; slanted Symbol).** A page that
    prints its lowercase Greek in Symbol slanted by its matrix has it set in URW's Symbol at the page's own median
    shear (`symbol_shear`, `slanted_symbol_greek`), where that differs from mathptmx's psyro (.167) by more than
    `SYMBOL_SHEAR_STEP` (.02); its \phi and \varphi are psyro's, f and j. Outside lib:2ffb2566c9f4 p79 (Word's Symbol
    at .22): θ at 11 pt, 400 dpi, 96 px from psyro's and 36 px from URW's at .22; glyph 16 -> 3; p77 19 -> 9.
  - **changed 2026-12-20 (003f1eb: Times brackets).** Under mathptmx, whose maths ( ) [ ] are CMR10's, a page that
    prints its ( or [ in an upright Times face and never in a TeX font takes Times' glyph for it (`times_parens`,
    `MT_PARENS`, `T_BRACKETS`); a MathTime page as before. A \left[ ... \right] keeps CMR's: Times' [ is shorter, and
    TeX took CMEX's next size. Outside lib:2ffb2566c9f4 p77: glyph 35 -> 19.
  - **changed 2026-12-20 (coordinator 1b4eec1c: maths glyphs flagged in both columns).** An OpenType Latin Modern
    page's script punctuation (= + ( ) [ ] / : ; ! ?) is drawn in the 10 pt design scaled (`otf_designs`'
    `inkotfpunct`), as LatinModernMath has no script designs for it; its letters, digits and symbols keep the 7 and 5
    pt designs. Outside Chats-5 p7: script = and + at 9.2 pt are 1 px from LMRoman10 scaled and 116 and 47 px from
    LMRoman7 at 400 dpi; flagged 62 -> 47, glyph 26 -> 11; p4 glyph 12 -> 12.
  - **changed 2026-12-18 (coordinator, eqlists T1 under d402747).** The rendering's picture glyphs leave pairing as
    the page's do (`picture_glyphs` on both sides): a reading that draws the page's picture (\cancel's LINE10) sets
    the same fonts, and since d402747 its copies came back unpaired. t-d64c8fcb58f61e65 (arxiv.2004.05631v1 p70)
    residual 0.0659 -> 0, unpaired B 12 -> 0; t-31931313873caf52 (p71) 0.1071 -> 0, 18 -> 0.
  - **changed 2026-12-18 (coordinator 323dfc80: upgreek's forms).** The preamble defines upgreek's upright Greek
    (`UPGREEK`: \upalpha .. \upomega, \upvar*, \Upgamma .. \Upomega) as upgreek's default sets it, Euler Roman at
    its code points, as text-mode glyphs (no maths family taken) and with \providecommand after the page's packages
    (newtxmath's own are kept). A reading may write a page's upright Greek so. Euler and [Symbol] are equally far from
    STIX's upright Greek (16 letters at 10 pt, 400 dpi: xor 2952 against 2932 px).
  - **changed 2026-12-18 (coordinator b948382c, eqlists T1 under 99b06ef).** An older newtxmath[libertine] page
    (LinLibertineI with its 7 and 5 pt designs) declares its maths sizes from its designs, for the size of its maths
    lines (`legacy_sizes`): script = its LinLibertineI7 glyphs' size, scriptscript = its LinLibertineI5's (else 0.75 of
    the script). `math_sizes` declared for the commonest size only and from five letters, so 2 script letters in
    9 pt maths beside 8 pt text declared nothing (or 8 pt only) and today's newtxmath set them in LibertineMathMI7 at
    6.58 bp against 7.27: style findings until 7ae9fde read LinLibertineI7 as maths, glyph findings after
    (t-ada1732f43f3ec89, t-1a0af95c2d7b04e0, t-117207698ab22a31). With the library's MathPix readings, LinLibertineI7
    flagged: 2006.07859 p1 2/2 -> 0/2, 1705.09391 p14 2/2 -> 0/2, 1709.03544 p3 29/30 -> 0/30.
  - **changed 2026-12-17 (coordinator, state 182's page-side U+FFFD records).** A page glyph with no Unicode is
    read by its name (`name_drawn`): a TeX extension name, a TeX maths name from the fonts' own tables
    (`TEX_GLYPH_NAMES`: prime, bardbl, lscript, ...; pieces stay U+FFFD), uniXXXX, else Adobe's glyph list
    (Apache-2.0; not pdftex's glyphtounicode.tex, whose TeX names come from a GPL package). MathTime Pro 2's symbol
    and extension fonts name each code by its ASCII position and are read through cmsy's and cmex's layout (MT2SYT's
    SI is the bullet). A U+FFFD glyph that draws a picture is drawing, not a character, and is counted in the new
    JUDGE1 field `picture_glyphs_a`: in a picture font (Xy-pic, LaTeX's line and circle fonts) or in a Type 3 font
    all of whose glyphs on the page are blank (`picture_glyphs`; held-out arxiv.1102.1889 p37: 44, ours unpaired_A
    27 -> 8, flagged 38 -> 21).
  - **changed 2026-12-17 (coordinator, held-out lib:b5bb54d3f554 p163).** A page whose scripts of scripts sit at the
    script size (k^2 in a \\tfrac's denominator, at 5.98 bp beside its k), with no glyph below the script size, has its
    scriptscript size declared as its script size (`nested_at_script`): LaTeX's 5 pt set the 2 at 4.98, 3 glyph
    findings and their fraction rules (ours glyph 4 -> 1). Not where smaller glyphs exist but are too few to vote
    (lib:58cb38b964dd p265's 5 pt digits).
  - **changed 2026-12-17 (coordinator, census of state 182's unpaired rows).** Three name rules and one face rule.
    latexsym's lasy codes are read as the symbols they draw (\\Box as "2" was paired against a \\Box; held-out
    lib:14fad4621f70 p178), and lasy is a maths face. Slanted Symbol (SymbolItalic) reads its Greek letters as Symbol
    does (lib:2ffb2566c9f4 p78). A MathTime glyph's name replaces the character its PDF gives only where the name is a
    Greek letter's (RMTMI's Gamma1 read as U+0174: held-out fncom-16-1078150 p3, 5 \\Gamma undecided -> style
    findings; MTSYN's U+2227 is not renamed to the n-ary and: lib:a9db7ec66ffd p2). On a page with lasy glyphs,
    \\lhd \\rhd \\unlhd \\unrhd are set from lasy, as latexsym sets them, not from amsfonts' msam
    (`LASY_PRE`; lib:5ff8fa17ee85 p6, ours flagged 46 -> 5).
  - **changed 2026-12-17 (coordinator, eqlists record t-ada1732f43f3ec89).** LinLibertineI with its optical sizes
    (an older newtxmath[libertine]'s maths italic, beside the text italic LinLibertineTI) reads xi, as MATHLETTER
    and LEGACY_ITALIC already took it: a right maths M or alpha was "maths_text" (arxiv.2006.07859 p1). On 3 columns,
    3 script letters each move from excused maths_text to glyph findings: the page's scripts at 7.27 bp against the
    judge's 6.58 (`line_math_sizes` does not see scripts at their design size), past LEGACY_SIZE.
  - **changed 2026-12-17 (coordinator, held-out lib:bd92b1f3ff42 p196).** Scan route: a line that fails to set as
    LaTeX is set again as written, character by character in T1 typewriter (`scanjudge.verbatim_tex`), and judged
    on its ink ("V L<i> VERBATIM"); it was NOT_SET and cost its whole ink. p196's 29 listing lines: residual ours
    0.899 -> 0.291, MathPix 0.867 -> 0.244. The no-snippet-PDF door still says NOT_SET.
  - **changed 2026-12-17 (coordinator, eqlists red on 62d559f).** \\inkownbf's one-shot \\textbf falls back to
    LaTeX's inside maths (\\ifmmode), and is spent globally: \\selectfont in maths mode set a display's \\textbf{x} as
    a maths italic x, not bold (arxiv.2310.03024v2, 6 T1 records exact on 63c6782, inexact on 62d559f; 1 -> 0 each).
  - **changed 2026-12-17 (coordinator, held-out lib:6e29eb223a57 p8, ours 5 -> 56 in state 182).** Two subsets of a
    face that share one TrueType program (BCDEEE+ and BCDFEE+TimesNewRomanPS-BoldMT, one FontFile2) each get the file
    under their own name (textpos): the second's glyphs found no program and were scored against the page's rendered
    ink, 51 glyph findings of the same character at 5 pt. Ours 56 -> 5 there.
  - **changed 2026-12-17 (coordinator, held-out lib:6e29eb223a57 p8).** U+2026 is set as \\dots, not NFKC's
    three periods (latex_text), and in an own
    face whose program draws an ellipsis as that glyph: its encoding is ec.enc with the ellipsis at slot 23 (T1's
    compound word mark), and \\textellipsis takes slot 23 in that face only (ownfont ELLIPSIS).
  - **changed 2026-12-17 (coordinator, red on board state 182).** BLEX (MathTime's big extension) is UNSETTABLE: TeX
    has Belleek's blex.pfb and no metrics for it. 3f8248e made it a maths face, so its pairs were judged on ink
    against the stand-in, and those glyph findings, excused as delimiters, still failed "formulas exact": board
    lib:3fe71b4ef018 p328 ours 5/5 -> 3/5, held-out lib:a38c1f512260 p149 7/7 -> 5/7 in both columns. Back to 5/5
    and 7/7 (board_run's own count on state 182's readings).
  - **changed 2026-12-17 (coordinator, ours' five most-flagged pages of board state 181).** (a) A page that draws
    Courier at 85% width (pdftex's NimbusMonL-Regu-Extend_850) sets \texttt in narrow Courier, pslatex's
    pcrr7tn/pcrr8tn (`NARROW_COURIER`): held-out atc24-zhong p4 ours 385 -> 330. (b) A line with inline maths takes
    `cm_scaled`'s design for its text where that design is sans, which maths does not draw (a figure
    label \textsf{GW with} $\mathcal{I}=10^0$ in CMSS12 at 6.2 pt: held-out lib:5eaca668d00e p12 ours 150 -> 88).
    (c) A line's first \textbf is set in the page's own bold face (`own_bold`, OWN_BF) where the line is in another
    family, most of its bold is the own face's and its first bold glyph is: exercise numbers in
    LinotypeAperto-SemiBold on CM lines, held-out lib:5fd87021b5be p166 ours 45 -> 23.
  - **changed 2026-12-17 (coordinator, census (b): a smaller inline typewriter).** A line whose typewriter glyphs the
    page draws at another size than the line's text sets the reading's \texttt at that size (`tt_size`, measured
    per line from the page's own typewriter glyphs, maths not voting; unchanged within TeX's 1%). Typewriter findings
    in ours: held-out 830_paper p7 31 -> 0 (8.97 bp in 9.96 bp text), p1521-yahya p1 24 -> 0; the other 5 typewriter
    pages unchanged.
  - **changed 2026-12-17 (coordinator, census: ZapfChancery -> pzc, a font fact).** A page that draws Zapf Chancery
    (ZapfChancery or URW's URWChanceryL) sets \mathcal in pzc, scaled as the page draws it against the text on its
    baseline (`chancery_scale`, measured per page, maths not voting, 1.0 within TeX's 1%): held-out lib:81173ff3c8a2
    p219 draws it at 12.26 pt in 10.91 pt text. Glyph findings MathPix 29 -> 1, ours 33 -> 14.
  - **changed 2026-12-17 (coordinator, three board faults from pdfdrill-85's check).** (a) A scaled CM family
    (`scaled_preamble`, 31c709b) declares its design's bold, italic, slanted and small-caps shapes too: only m/n was
    declared, so a reading's \textbf in such a line was set regular (board lib:b21e554b9232 p201 \textbf{SGA3}: ours
    style 5 -> 1; held-out2 lib:327a74fce1f2 p79 ours 19 -> 2). (b) Under mathptmx, a page that draws bold maths
    italic takes \boldsymbol's letters from newtx's ntxbmi (`BOLD_MATHS_ITALIC`), read as xbi: mathptmx has none,
    and they fell to Times italic (board lib:c57ac038ae5f p293: style ours 69 -> 0, MathPix 139 -> 70). (c) BLEX,
    MathTime's big extension, is maths (`style`) and a MathTime face (`MATHTIME`): its \biggl[ and \big/ were style
    findings "text read as maths" (board lib:3fe71b4ef018 p328, 7 in each column), now glyph findings of a design
    the judge has none of, excused as delimiters like MTEX's.
  - **changed 2026-12-17 (coordinator, census (4) CM/LM: a CM page set in sans): where most of a CM page's text is
    CM's or Latin Modern's sans (CMSS, LMSans, SFSS), plain text is set in sans (`CM_SANS_DEFAULT`, \familydefault
    \sfdefault).** Held-out lib:768c5289d419 p4 is LMSans12 throughout: MathPix's plain text was set in LM Roman,
    958 glyph findings of the same character -> 6; ours, written \textsf, unchanged. A serif page's sans heading and
    a Times page's CMSS do not take it.
  - **changed 2026-12-17 (coordinator, pdfdrill-85's style census: Adobe's short bold): a font name with Bd
    (capital B, no lowercase letter after it: BdIt, BdCn, -Bd) reads bold (`style`).** AdvCaeciliaBdIt read italic only and
    HelveticaNeueLTStd-BdCn plain, so a reading that lost the bold was not a style finding: held-out
    lib:23273a9ca353 p1 ours style 210 -> 237, board lib:44e3840fd17e p378 ours 0 -> 5 (a bold running head read
    plain). A lowercase hash ending in bd (AdvTT names) is none.
  - **changed 2026-12-17 (coordinator, census (4) CM/LM: \mathcal under mathptmx): where the preamble takes
    mathptmx and the page draws calligraphic capitals in CMSY and has no RSFS, \mathcal is CMSY's (`CM_CAL`).**
    mathptmx's own \mathcal is rsfs10; a Times page with CM's maths symbols prints CMSY's. Held-out rph8-g15q p8:
    ours 44 -> 10 glyph findings, MathPix 95 -> 61 (\mathcal{X}, \mathcal{Y}, xor 530 against rsfs10).
  - **changed 2026-12-17 (coordinator, census 2c: faces TeX has no copy of): where the page's family is TeX's own
    or cannot be made, a named text face TeX has no copy of beside it is still set from the page's own program
    (`ownfont.preamble`), not only the typewriter; a nameless one (F1, a figure's CIDFont subset) is not.** Held-out
    lib:5fd87021b5be p166's LinotypeAperto headings on a CM page and lib:2ffb2566c9f4 p78's OfficinaSans-Bold on a
    Times page were set in the page's family: ours 80 -> 45 and 49 -> 12 glyph findings. Pages that were mostly
    unmeasurable for lack of such a face are now measured (334 columns: 1896 -> 181 unmeasurable glyphs).
  - **changed 2026-12-16 (coordinator, rule 4: italic context regression): a formula's \text words that the page
    draws upright in the line (`text_words_shape`) are no italic context, whatever the line's letters and the text
    above say.** On a mathpazo page the maths italic is a text face (URWPalladioL-Ital), so a display's own letters
    read italic; under an italic theorem above, 56c4671's band then set an upright \text{and} italic: eqlists-26's
    T1 records t-21147738ebdc3a27, t-e1111c92bc20aeb3, t-aa04caa16c89b448 went exact -> inexact on 3cf4cdc. Drawn
    italic, the context still decides: an upright reading of \textit under upright prose stays a finding.
  - **changed 2026-12-16 (coordinator, scans: a fairness fault): on a page that draws no text, a glyph finding of
    another character is undecided by ink (`undecided_ink`, G kind u) where another reading of the page (--peers,
    `peer_reads`: each judged on its own) has the same character at that page glyph.** Two readings then agree
    against the text layer, an OCR's: by eye on 400 dpi crops, BH3 p91 MathPix 41 of 41 and BH1-9add65ca p113 59 of
    61 such findings were the layer's error, and the judge charged them to the reading. Accepted risk: two readings
    that share one error become undecided, not right. Without peers, and on a born page, nothing changes.
  - **changed 2026-12-16 (coordinator, item 4 NimbusRomNo9L): a faked small capital does not vote for its line's size
    (`fake_small_caps`): a capital at 0.8 (SMALL_CAPS, PSNFSS's ptmrc8t: ptmr8r at FONTAT 0.8) of a capital of the
    same font directly before it in its word, on its baseline, or at the size of such a small capital before it.**
    A Times bibliography in \textsc names was set at the small capitals' 6.4 pt for the page's 8: held-out
    lib:8dc6142e3c71 p10 ours 230 glyph findings -> 94, MathPix 691 -> 671; lib:f5aefb01ab08 p1 ours 40 -> 29. What
    remains there is the reading's own: full capitals (KNÖPPEL) where the page has small ones, which main hid by
    setting the line at the small size. A run of \footnotesize capitals after a space is its own size.
  - **changed 2026-12-16 (coordinator, rule 4: script size 1b regression, second fix): on a page that declares no
    maths sizes, a line's commonest script vote at TeX's own scriptscript size for that line size (mathpazo's and
    mathptmx's 6 pt at 10, `tex_script_sizes`) declares nothing.** Nested scripts outvote their scripts
    (\phi_{\mathsf{cod}_{F_1}}), or vote alone where the scripts are \mathsf at cmss8's design size: 1b declared
    6 pt as 10 pt's script size, and 9 of eqlists-26's 15 records of arxiv.2002.06055 stayed inexact after the
    design-size fix (p101 0.027 -> 0.784). A measured size TeX does not set (MathType's 5.8 at 10) is still declared.
  - **changed 2026-12-16 (coordinator, italic context for a rectangle): a reading of one formula line alone (rects.py)
    has no text line above it, so its italic context is read from the page's own text in a band 7.2 line sizes high
    above the line, over its width (`page_above`, ALONE_CONTEXT_SIZES), by the same test: 10 letters or more, most
    of them italic.** On a full page nothing changes (a reading of one line only). Before it the rule of
    0bb2fad could not fire in --rects mode at all: eqlists-26's 65 T1 rectangles, 486 -> 475 letters.
  - **changed 2026-12-15 (coordinator, 2c): a typewriter face TeX has no copy of (Adobe's Courier Std, Monotype's
    Courier New) is set from the page's own program, also where the page's text face is TeX's own.** Courier
    itself (base 14) is URW's Nimbus Mono's twin and stays. Held-out lib:53c1befd6df2 p231: ours' 60 glyph findings of
    the same character (Courier Std against Nimbus Mono) -> 0, so the pair is measured, not left undecided.
    lib:4305baa96701 p178: ours' \\texttt in Courier New, 143 style findings against Nimbus Mono -> 0. A whole line in
    the page's own typewriter takes it whether the reading wrote \\texttt or not (JudgeOwnFonts, coordinator
    2026-12-01), so MathPix's code lines on lib:53c1befd6df2 p231, read as plain text, are no longer 219 style
    findings; an inline \\texttt lost in a Times line is still one, and a wrong letter stays a finding.
    A character of a line's plain text that the line's own face has no glyph for is set in the page's TeX face
    rather than dropped by TeX (lib:53c1befd6df2 p231: its Courier Std subset has no =, 8 page glyphs had gone
    unpaired in each column); and a subset's figure variants (zero.tnum, one.osf, ...) stand for the digits it has no
    plain glyph for (fncom-16-1078150 p3, MuseoSans-500: 20 digits unpaired in each column -> 0). A small cap a.sc
    does not stand for a. A page's own typewriter is used alone (its text face TeX's) only where TeX has no copy:
    Inconsolata counts as TeX's (zi4, set by the judge), so a Times page's Inconsolata URL stays in zi4.
    With it, Elsevier's hashed names are read as they are: AdvTT74b11a14.I is italic, not a typewriter ("tt7" in the
    hash), so pomp_2024 p13's italic table head read plain is a style finding (ours 59 -> 194, MathPix 11 -> 139);
    its italic program had been taken as the page's typewriter and set those lines, which excused them.
  - **changed 2026-12-15 (coordinator, the board's face-only formulas): a page that prints most of its lowercase
    Greek in upright Symbol has \\alpha ... \\omega set in Symbol** (psnfss's U/psy; \\phi its phi1, \\varphi its phi,
    \\epsilon stays the maths font's). Held-out lib:382635c9325b p3: α, δ, θ in StandardSymL against CMMI's italic,
    a glyph finding in every column (ours 31 -> 6, MathPix 38 -> 13). Upright is read from the drawing, the text
    matrix times the page's: lib:2ffb2566c9f4 p78 slants Symbol by 0.22 and keeps CMMI's. A Latin letter or another
    Greek letter stays a finding.
  - **changed 2026-12-15 (coordinator, the board's face-only formulas): \\mathscr in a script face TeX has no copy
    of is set from the page's own program, at the scale the page draws it** (`own_script`). Held-out
    lib:45f88c7592a6 p159: Harman-Script at 0.8 of the text size; MathPix's right \\mathscr{D} was a glyph finding
    against RSFS like ours' wrong plain D. \\mathcal stays CMSY's: with one script face nothing shows which the
    author wrote. A plain letter, or another script letter, stays a finding. Not reached: a script face embedded as
    a CID-keyed CFF (the judge's Fonts extracts none), where \\mathscr stays RSFS as before.
  - **changed 2026-12-15 (coordinator, the board's face-only formulas): on a page whose maths is an OpenType maths
    font's, operator names (\\ln, \\sin) are set in the page's text family at the text size**, as unicode-math sets
    them; its maths stays at the maths font's size. Board Chats-5 p6: DejaVuSerif's ln at 10.91 pt beside
    LatinModernMath at 13.19, set in Latin Modern at the maths size, a glyph finding in every \\ln of either column.
    ln read as two italic letters, or as \\lg, stays a finding.
  - **changed 2026-12-15 (coordinator, size rule): in a face TeX cannot set, a text glyph from 0.5 % off its line's size
    is compared at its own size** (SIZE_MIN_STANDIN; 2 % elsewhere, SIZE_MIN). Measured first, over the gate's 43 pages
    (ours): text pairs 0.5-1 % off have no glyph finding, 1-2 % off one in a stand-in (lib:1d64dbbf9e45 p4,
    TimesNewRoman,Bold H at 9.86 pt set 9.96, beside 3481 right pairs) and 74 on one line in CMR12 at 7.06 pt
    (lib:5eaca668d00e p12), whose step is the reading's design size and stays. 12 % stays a finding.
  - **changed 2026-12-15 (coordinator, pdfdrill-85's faces): a page's bold faces count for their family.** The
    line's own family was decided by its regular (italic) face alone, so a formula printed bold kept CM's maths fonts
    (lib:265db6b0a169 p110, displays in SourceSansPro-Semibold and -SemiboldIt: ours 60 glyph findings, now 19), and
    two bold italic letters beside two italic ones were a tie (fncom p3, \boldsymbol{F} in MinionPro-BoldIt). The
    reading's markup chooses the weight, so a bold letter read plain stays a finding. A character the page prints in
    bold alone stays the maths font's.
  - **changed 2026-12-15 (coordinator, T1 on 0c2c880): a bar is height-checked only at its own numerator and
    denominator.** The nearest row on each side must start within two glyph heights of the smaller side; else it is an
    underline or an overline over the next line, and its height is not the check's (T1 arxiv.0903.2087 p12:
    \underline under subscript letters of a gather*, the next line 146 px under it, 4 rules missing and 4 invented).
  - **changed 2026-12-15 (coordinator, T1 on 0c2c880): a page whose maths families run out is set without its own
    faces.** The own faces' symbol fonts and the author's packages (bm) can take more than TeX's 16 maths families
    (T1 arxiv.1901.05797 p5: 3 exact records NOT_COMPILED, "Too many math alphabets used in version normal"). On that
    error, or "Too many symbol fonts declared", the page is set again as before the own faces, and JUDGE1 gains
    `own_faces_off 1`. A judge never makes a record uncompilable.
  - **changed 2026-12-15 (coordinator, step 2b): a digit, bracket, brace or punctuation mark of a maths italic font
    (style "xi": CMMI, MathTime's MTMI) is not italic.** Such a font draws those upright; italic was its name, not the
    glyph's, so MTMI185's ( against CMR's was "italic lost" on a right reading (lib:53c1befd6df2 p231: 22 style findings
    of ours, now 3; lib:7e9f02b4f39f p287: 96, now 0). Letters and \partial stay italic there, so \mathrm or \mathbf for
    an MTMI letter stays a finding (planted on three MathTime pages, all red); an excuse removes style findings only.
  - **changed 2026-12-15 (coordinator, step 2a): a formula's letters a-z A-Z are set in the page's own italic where the
    page prints them in it.** They came from CMMI, and each right one was a style finding (held-out fncom-16-1078150 p3,
    MinionPro-It: 114 in ours; lib:a5bfafbb1e44 p8, CharisSIL-Italic: 72). The page's line decides: more than half of its
    italic letters in one own italic face, and none of its letters in a font not the page's own. Only letters that face
    has in the PDF; \mathrm, \mathbf, \mathit still switch (class 7). A wrong letter stays a glyph finding, an upright or
    bold one too (maths style).
    Two characters both drawn by the page's own program are told apart at TWIN_THRESHOLD, as a trusted pair, also where
    a CID font names no glyph: the same character draws the same up to rasterising there (solid 0 on 2898 of 2945 such
    pairs on fncom p3), and a b read o at 4.5 pt on lib:a5bfafbb1e44 p8 was solid 5, under THRESHOLD.
  - **changed 2026-12-14 (coordinator): a fraction bar 1.5 px (400 dpi) or more off its own height is a finding.** Two bars
    that explain each other within 2 px could still be 3 px apart. The rendered bar is measured against its own numerator
    and denominator (`judge.bar_shift`: the paired glyph row nearest it on either side, the smaller of the two offsets where
    both say one direction), so a line or a numerator set elsewhere is no bar finding. It counts as a rule missing and a
    rule invented, as a bar 4 px off did before. JUDGE1 gains `lines_bar_unchecked <n>` where n > 0: the lines with a
    fraction whose bar's height could not be checked (below). Bars without glyphs on both sides (roots, overlines) and
    bars further than 6 px apart are as before.
    - Only where the row over the bar and the row under it each have a glyph in one font on page and rendering, and no
      glyph of the line is in a face TeX lacks. A maths font
      TeX lacks has heights of its own (MathTime on board lib:3fe71b4ef018 p328: up to 2.9 px), so there a bar 3 px off can
      still pass (held-out lib:7e9f02b4f39f p287).
    - Only up to 6 px. A bar further off is another bar, and the rule check above says what is missing.
    - The limit is the authors', fixed before any reading was looked at: 660 T1 records drawn at random, 1,121 bars, the
      largest 0.89 px off.
  - **changed 2026-12-14 (coordinator): MathTime Pro 2's codes are read by a table** (`judge.MT2_CODES`, font kind and
    glyph name -> symbol, 16 entries, a test each). The page's text layer has the code as a letter (`!` for an arrow, `.` for
    a parenthesis); a G line now has the symbol. A known glyph is no wildcard: the same symbol is right, another one a
    glyph finding, and neither counts in `wildcard`. Only codes proven by shape and by a formula on a page are listed;
    the others stay wildcards, `u` where they cannot be told. A sign has no slant there (MathTime keeps `( ) . , /` in
    its italic).
    - A pair whose rendered glyph has neither a character nor a shape to compare (the foot of TeX's \mapsto) has no
      witness and is `u`. It passed before: 9 times in 715 stored outputs, all in MathTime Pro 2.
  - **changed 2026-12-14: two inner bars of one width are no frame to each other.** A fraction over a fraction in a third
    has two inner bars; each was taken for the other's enclosing bar, so no glyph was left beside them and their offset
    came from another row (held-out lib:7e9f02b4f39f p287: 4 px low). An enclosing bar is now more than 4 px wider.
    - Gate: 112 columns on 52 pages, 0 failed; rule boxes move on 3 of them, no count changes.
    - **Known limit, older than this change (closed by the height check above for fractions in fonts TeX has): a bar 3 px (400 dpi, 0.54 pt)
      off its height can pass.** A rule counts as
      explained when half its pixels lie within 2 px of the other side's, and bars are 2 to 3 px thick. One bar moved in a
      copy of the page: 4 px up or down is always a finding, 3 px on some pages only.
  - **changed 2026-12-14 (coordinator): `u`, undecided, in the G line's last field.** A flagged pair of two different
    characters in a face TeX does not have, whose glyph name does not confirm the page's character, was counted as
    nothing (since bb2b867): a planted 8 for the printed 5 stayed unreported (held-out lib:2e7715ad935a p202). Now: `-` where
    the shape clearly favours the reading (the page's text layer is wrong: D for =) or both are one drawing spelled two
    ways (`judge.one_drawing`: one list, a test per pair); `g` where it clearly favours the page's character, and on
    MathTime Pro 2 where shape and text layer agree against the reading; else `u`: neither right nor wrong. JUDGE1 has
    `undecided <n>` where n > 0. Outside MathTime Pro 2 such a pair is in `unmeasurable` too, as before. A `u` is not in the residual and no glyph finding; a reader of the G lines counts it apart.
  - **changed 2026-12-14 (coordinator): a page set in its own programs because no TeX family has its face takes its maths
    sizes from the page.** They were worked out and not declared, so its scripts had LaTeX's sizes (held-out
    fncom-16-1078150 p3, MinionPro: subscripts at 6 pt for 7.6). And where maths letters and digits are fewer than three
    at the second script level, a text face's letters there vote too (the same page: 6 pt, not half of 9).
  - **changed 2026-12-14: two equal characters side by side are never paired crosswise.** `))` in a line that had drifted by
    more than a parenthesis's width read as two spacing findings (held-out lib:8ca48a6a4709 p130, MathPix L26).
  - **changed 2026-12-14 (eqlists): six more author packages in `--rects`, each only where used.** accents, array,
    ifthen, relsize, bigstrut and nicefrac were refused (status ERROR). Some of them set anew what LaTeX has itself,
    so a named one is loaded only for a formula that uses one of its commands, itself or through its `macros`
    (`rects.uses`): \accentset \underaccent \undertilde, or an accent over a group with \smash or a phantom and a second
    accent; \bigstrut or a column specification with > < ! m b; \ifthenelse; \mathlarger \mathsmaller \larger \smaller
    \relsize; \bigstrut; \nicefrac. Any other formula keeps its preamble byte for byte (8,870 of 8,870 T1 formulas with
    the six named, macros not counted). Seven formulas that need them: NOT_COMPILED without, 0.0000 with.
  - **changed 2026-12-14 (coordinator): NOT_COMPILED names the undefined command.** `N L<i> NOT_COMPILED`, `TEXERR` and
    the rects column `tex_errors` read "Undefined control sequence. \foo": the command TeX's log breaks its context line
    after, also inside a macro. Other errors are as TeX writes them (a missing array.sty: "Illegal character in array arg.").
  - **changed 2026-12-14 (held-out lib:a66626da9d06 p197): a text row in two sizes.** A table row prints its numbers at
    20.2 pt beside words at 15; every letter was right, and 23 (ours), 20 (pdfbench) were glyph findings.
    - With maths in it the row was set at 20.2: its words, 0.74 of that, were taken for scripts. The smaller glyphs of a
      line are scripts only where one stands more than 0.1 em off the larger ones' baseline (`line_size`).
    - A whole word the page prints up to 1.5 times larger than its line (SIZE_UP) is compared at its own size, as a step
      of 10 % is (`resized`, `whole_words`): one size, one baseline, on text lines, also beside inline maths but not for
      the maths' own glyphs. Never a smaller word: small capitals the reading lost stay findings. Nor a word of two sizes.
    - p197 with both 2026-12-14 changes, glyph findings: ours 299 -> 0, pdfbench 234 -> 0, MathPix 216 -> 2, both a
      hyphen read for an en dash.
  - **changed 2026-12-14 (held-out lib:a66626da9d06 p197): a TrueType letter is drawn from its outline too.** Without
    one it was cut out of the rendered page, with its neighbours' ink in the window; the page spaces its letters up to
    5 px otherwise than the reading, and 274 of the 299 letters counted wrong in our column were right. From the
    outlines each letter is compared alone, as Type 1 letters are since 2026-12-10. Glyph findings before -> after:
    ours 299 -> 23 (one table row in two sizes), MathPix 216 -> 2, pdfbench 234 -> 20.
    - `inkcmp glyphs` reads glyf, loca and post (tt_load): simple and composite glyphs, no instructions. A glyph goes by
      its number, as `mutool trace` writes it, or by its `post` name; a name two glyphs carry finds none.
    - `Fonts` finds the program by the font's full name, and only where one program carries it: a number means another
      glyph in another subset. Two fonts of one name, a composite placed by points, a damaged entry: the letter is
      compared as page ink, as before.
    - A ligature the page draws as one numbered glyph (`setter.id_ligatures`) where the reading sets its letters apart is
      compared with the neighbours, not alone (lib:a5bfafbb1e44 p8: 19 right f's flagged at solid 85).
    - A letter in a face TeX cannot set still meets its stand-in: Arial's 1, Noto's 7, Cambria's braces are new findings
      at solid 7 to 35 on five pages. Their outlines equal the page's ink (solid 0 to 2); the ink had hidden the difference.
  - **changed 2026-12-14 (held-out lib:482886358b85 p1): the top of a letter in a font the page does not embed is no
    page rule** (`letter_ink`). mutool and poppler each draw such a font in a substitute of their own; the letter boxes
    are mutool's, the ink is poppler's. Its small letters stood 5 to 7.4 px over their boxes, more than OWN_PAD_A, and
    559 tops of letters were 559 missing bars in every column. A mark is the letter's own ink only where all three hold:
    - it is joined to the ink of a letter in a font the PDF does not embed (`not_embedded`: pdffonts);
    - every column of it lies over such letters, and it leaves their boxes by 0.15 em at most (SUBSTITUTE_PAD);
    - no drawing command may leave ink there (`ink_commands`: fills, strokes, images, from `mutool trace`). A fill too
      light to be ink is none: the grey ground of a box. A page with a shading or a pattern, or whose commands are
      not read, excuses nothing.
    - Each excused mark is told: "# letter ink, no bar: <n> marks over letters in <font>, ..." in judge.out.
    - Not new, for any font: a bar that touches a single letter and is no wider is that letter's ink (OWN_PAD_A).
  - **changed 2026-11-28 (coordinator, pdfdrill-51's held-out run, 96 born pages): faces with no twin, URW Gothic,
    and the setter's `\textsf`.**
    - On each page below, every glyph finding pairs the same letter, so these findings are shape differences
      between two designs, not reading errors.
    - Times New Roman, Times Ten and Quadraat Sans are `unsettable`, so their pairs count as unmeasurable.
      Tinos, Times New Roman's metric clone, is no twin either: lib:a66626da9d06 p197 set in Tinos flags
      1415 of 1550 pairs.
    - A line mostly in URW Gothic L is set in `pag`, avantgar's copy of that same program.
    - The setter reads `\textsf` as the page's sans face of the face, or as the face without it; it reads
      `\textsl` as italic (setter c6b75f4).
    - Measured on ours, glyph findings before → after:

      | page | before | after | notes |
      |---|---|---|---|
      | lib:2d00cd5eafc2 p195 | 704 | 0 | b_unpaired 280 → 0 |
      | lib:a66626da9d06 p197 | 670 | 0 | 1550 unmeasurable |
      | lib:7e9f02b4f39f p287 | 715 | 10 | 1301 unmeasurable |
      | lib:24ebb7777b90 p263 | 539 | 34 | 17 Times New Roman pairs unmeasurable |

    - The 49 board jobs are byte-identical before and after each of the two commits.
  - **changed 2026-11-28 (coordinator, board 124): the setter's TeX-tree glyphs are found, and a stand-in's are
    unmeasurable.**
    - A letter the page's subset lacks is set from the TeX tree's program (`tex_type1`). Its BaseFont was the file's
      stem (utmr8a.pfb → UTMR8A), while the program calls itself NimbusRomNo9L-Regu, and the judge finds a program by
      its own FontName. So every such glyph was `O … no font holds the glyph` and counted unpaired on both sides
      (lib:88d76967110e p170 L54, two F's). The BaseFont is now the program's FontName.
    - Where that program is another design than the page's font (`setter.stand_in`: the fallback's FontName is not
      the page font's name, e.g. NimbusSanL for CircularStd through LAST_RESORT, Nimbus for Adobe's Times-Roman), the
      pair's shape measures the stand-in, so it is unmeasurable like an UNSETTABLE face. JUDGE1 counts it as
      `stand_in` (printed only where non-zero). The TeX copy of the page's own font (NimbusRomNo9L-ReguItal for
      NimbusRomNo9L-ReguItal) is judged.
    - Born jobs: 44 of 49 byte-identical. The 5 that move have no `no_outline` left: 2311 p10 MathPix and ours
      a_unpaired 5 → 0 and b_unpaired 5 → 0 (glyph unchanged, the ( ) 6 now judged as style); 69bc p16 MathPix
      a_unpaired 10 → 5, b_unpaired 8 → 3, stand_in 5 (glyph 10 unchanged); 88d7 p170 MathPix and ours a_unpaired 3 → 0,
      b_unpaired 3 → 0, the Optima F's unmeasurable. Board 124's ours reading of 88d7 p170: a_unpaired 2 → 0,
      b_unpaired 2 → 0, glyph 0.
  - **changed 2026-11-28 (coordinator, board 123: ours' last non-zero born pages): small caps, inkless glyphs, size
    steps.** Three judge causes, each measured on its page; the other 47 of the 49 board jobs are byte-identical, and
    the two that move are lib:88d76967110e p170 (the second cause).
    - Faked small caps on the setter route. psnfss's Times small caps are the capitals at 0.8 in the regular font
      (2311.09533v3 p10 L4 "AGREE": A at 10.91 pt, GREE at 8.73 pt in NimbusRomNo9L-Regu). The setter had no program of
      a small-caps face, stripped `\textsc` and set "gree" in lower case. Where the page has no small-caps program and
      shows faked capitals (`caps_scale`: capitals at 0.6-0.9 of the glyphs on their baseline beside them, the median;
      0.800 here), a lower-case letter in `\textsc` is set as its capital at that scale. A page with none is set as
      before. 2311 p10: ours glyph 4 → 0, Gemma4 8 → 4; MathPix unchanged.
    - A page glyph drawn by a space glyph is no page glyph (`inkless`). lib:88d76967110e p170 L7 draws code 32 of a CFF
      Times-Roman, whose `space` has no outline, under ActualText U+00AD, and mutool's text reports a soft hyphen there.
      Side A counted it as unpaired in every reading. Dropped only where the trace gives the glyph a space's name AND a
      space's character, so a soft hyphen drawn as a hyphen stays. a_glyphs 5025 → 5024, a_unpaired −1 in all three
      columns.
    - A text line's size step (`resized`). A reading line has one size: the judge sets it at the commonest page size
      in its box, and no reading can say that two glyphs of it are 8.5 pt in an 8 pt line (lib:69bc5c71b881 p16 L90,
      the folio "16" of the footer; its 6 at solid 119 in the page's own CircularStd-Bold, so not a substitute's
      shape). On a text line, a pair whose rendered glyph is at the line's size and whose page glyph is 2-10 % from it
      is compared with the rendered glyph scaled to the page glyph's size. A script (0.6-0.85), a faked small capital
      (0.8) and a glyph the reading set at another size are outside it and still differ. `resized` in JUDGE1 counts the
      pairs (printed only where non-zero). 69bc p16: ours glyph 1 → 0 (resized 2); MathPix and Gemma4 unchanged.
    - CircularStd stays settable: the setter draws it from the page's own font program, and every other glyph of the
      page pairs at 0. UNSETTABLE is for faces with no program anywhere, which is not this case.
  - **changed 2026-11-27 (J6): font expansion and Latin Modern.** Two causes on one page:
    - microtype's font expansion draws a justified line's glyphs up to 2–3 % wider or narrower, as the glyph
      matrix's x scale against its y scale. Where the page glyph's matrix is upright and that ratio is within 3 %, the
      rendered glyph and its window neighbours take the same ratio (`expanded`). Only the ratio, never the size: a
      reading at the wrong size still differs.
    - a page in Latin Modern (LMRoman) is set with \usepackage{lmodern}, LM's own designs, where T1 cm-super had
      been used.
    - Board lib:c9daf79960c3 p68: ours 0.0123 → 0.0053, MathPix 0.0247 → 0.0170, Gemma4 0.0223 → 0.0147 (11 a, i, b
      findings at the right place went). 0864 p4 Gemma4 +0.0002: one e at solid exactly 7, the threshold. The
      other pages with expansion (1805 p3, 2311 p10) are unchanged.
  - **added 2026-11-27 (J4):** each G line ends with what JUDGE1 counted for the pair: `g` glyph finding, `s` style
    finding, `-` none. A flagged pair in a face TeX cannot set (MathTime, Optima, Myriad Pro) is `-`, and a pair in
    the wrong place is `g` in any face. A reader of the G lines (board_run's finding_boxes) can then count as the
    residual does. JUDGE1 is unchanged: byte-identical on the 49 board jobs, and the G lines differ only by this field.
  - **changed 2026-11-26:** on a page whose text is OT1 Computer Modern (CMR fonts, no cm-super, not T1 bitmaps),
    the reading's \textquotedblleft and \textquotedblright take cmr's own OT1 glyphs (92, 34), as the page's TeX set
    `` and ''. The judge's T1 set them from cm-super's SFRM, another design: cmr10 against sfrm1000 at 10 pt gives
    xor 88, solid 21. On board 2103.01507 p118 a reading's correct quotes flagged at solid 58 and 9, and now pair
    at 0 (ours 0.0013 → 0.0004, the one row of 49 that moves). The single quotes are the same design in both.
  - **changed 2026-11-26:** the setup loads mathrsfs, so `\mathscr` sets RSFS, as a page that prints it does (board
    lib:b21e554b9232's PDF has rsfs10). Before, a correct RSFS reading was NOT_COMPILED ("Undefined control sequence").
    The package only declares the alphabet: the 49 board jobs are unchanged, and no judged board line uses \mathscr.
  - **changed 2026-11-24 (T-0158 J2):** a Type 3 font with no name (mutool: `Type3 (106 0 R)`, dvips's PK bitmaps
    through Ghostscript) names no family, so it does not vote. The page's named fonts say the family, and a page with
    none stays unmapped. Its glyphs are compared against the page's ink like any Type 3 glyph. Its size does not vote
    on a line's size either: it is the Tf size times the FontMatrix, 0.12 for 10.95 pt CM, because the PDF defines no
    em for a Type 3 font. A line with no voting glyph takes the page's commonest named size, where it used to take
    10 pt. arxiv.0910.1368 p12 (pdfdrill's reading) was FONT_UNMAPPED, with its 6 T-0158 rectangles NO_TEXT, and is
    now judged (see the J2 report for the counts).
  - **changed 2026-11-25 (J2 remainder): the reading is set in the page's own bitmaps.** A page whose text is in
    nameless Type 3 fonts, with no cm-super outline on it, has its reading set by pdfTeX with a map that leaves out the
    T1/TS1 text fonts (ec*, tc*). pdfTeX then falls back to PK at dvips's resolution and mode (600 dpi, ljfour), and
    METAFONT's output goes to the job's folder (VARTEXFONTS). A T1 page (ligatures at codes 27–31) is set in
    t1cmr.fd's designs (ecrm1095 at 10.95 pt); fix-cm would scale ecrm1000 there. A rendered glyph in such a font is
    the reading page's ink: the C core's `pageb` line and side `=k`, registered within 2 px. pdfTeX writes no ToUnicode
    for PK fonts, so their raw codes (`hexc`) are read through T1 (cm-super-t1.enc, glyphtounicode.tex).
    - Measured: the 12 pt OT1 fixture `type3-dvips-bitmap.pdf` went from 14 of 70 clean bitmap pairs flagged to 0.
      The 11 pt T1 fixture `type3-dvips-ec.pdf` has 0 flagged and nothing unpaired.
    - Correction to the entry above: "43 of 590 on p12" was wrong. 41 of those 43 are p12's running head, which the
      page sets in small caps and the reading as capitals; that is a reading difference, not noise. The other 2 are
      body glyphs at solid 7, and they stay 2 with the bitmaps (n solid 8, h solid 7).
  - On the board's two-column pages that both readings had failed alike: lib:69bc5c71b881 p16 (CircularStd) is now
    FONT_UNMAPPED, where it had been 0.97 for both readings.
  - 1805.01788 p3 (Libertine): MathPix 0.569 -> 0.145 and ours 0.578 -> 0.188, now mostly style findings (lost
    italic/bold: 550 and 591) rather than glyph findings.
- **Engine.** It stays pdflatex. 040123 p2 gives identical G rows (176 of 2857).
- **Tests.** `tests/test_judge.py` JudgeLinesThatDoNotCompile: two U+2212 pair with 0 flags; a line with an
  undefined macro is NOT_COMPILED while the other two lines pair; `latex_text` and `style` unit cases. Removing the
  minus mapping or the isolation fails them.

**Unpaired ink (coordinator's decision, 2026-11-17, rule 1).** JUDGE1 now always prints `unpaired_A`/`unpaired_B`
(line-level, from the alignment) and the page-wide `a_glyphs` (every glyph of the original page), `a_unpaired`
(original glyphs that paired with nothing: outside any judged line, in an empty or uncompiled line, or skipped by
the alignment) and `b_unpaired` (rendered glyphs with no partner).
- The board's ink residual = (findings + a_unpaired + b_unpaired) / a_glyphs. flagged/paired stays beside it as
  "residual among paired".
  - **as of 2026-11-22 (T-0158), one definition for the board (board_run.py) and for `inkcmp-judge --rects`:**
    residual = (glyph findings + unpaired page glyphs + unpaired rendered glyphs + rules missing + rules invented)
    / (page glyphs + page rules). For --rects, "page" is the page glyphs and rules whose centre lies in the rectangle.
    A glyph in a face TeX cannot set (unmeasurable: MathTime, Optima, Myriad Pro) has no shape finding but STAYS in
    the denominator: its presence is measured. Leaving it out (2026-11-21 to 2026-11-22) put a mostly-MathTime
    rectangle at 22 / (58 - 45) = 1.69.
- The reason: a reading that merges lines leaves glyphs unpaired, and flagged/paired did not see them (dev2 tables:
  ours 4732 unpaired original glyphs, ours+ink 661).
- 040123 p2: G rows unchanged; a_glyphs 3133, a_unpaired 276, b_unpaired 0.

**One owner line per original glyph (2026-11-17, rule 4).** Where a reading's line boxes overlap, the judge paired
an original glyph once per box. On board 2312.11532 p7 ours+ink, 3396 pairs came from 3325 glyphs, so a_unpaired
was negative. Each original glyph now belongs to the smallest leaf box that holds its centre. 040123 p2: G rows
unchanged. Test: a reading with one line boxed twice pairs no more glyphs than the page has, nor more than the
clean reading. Pairing per box fails it.

**Accents (2026-11-17, rule 4; found by pdfdrill-a2 on 2103.01507 p118).**
1. An accent glyph above a tight line box (`\bar{M}`: the macron at 201-202 px, the box from 203) belonged to no
   line and was unpaired on both sides. An unowned accent (macron, hat, tilde, dot, dieresis, caron, breve, ring,
   vector arrow, combining marks) now belongs to the line of the nearest owned glyph directly below it, within one
   glyph height.
2. On that board page there is no macron glyph at all: it sets `\overline{M}`, a drawn rule, where MathPix wrote
   `\bar{M}`. A rendered accent with no partner is now placed relative to its base's partner and XORed against the
   page's ink there (`accents_on_ink`). The bar is measured, not counted as invented ink.
   - MathPix p118: 26 rendered macrons, b_unpaired 36 -> 10. The 26 are now findings (solid 11, a real difference:
     the overline is a longer rule at another height). The ink residual is unchanged; the classification is right.
   - A reading that drops the accent still leaves the page's ink unmeasured (a rule) or the page's macron unpaired
     (a glyph).
- The line crop margin is 30 px at 400 dpi (was 7.5), so ink above a tight box is inside the crop. 040123 p2: G rows
  unchanged.
- Tests (JudgeAccents): `\bar{M}` read as `\bar{M}` pairs clean; read as `M`, the page's macron is unpaired;
  `\overline{M}` read as `\bar{M}` gives accents_on_ink 1 and b_unpaired 0. Dropping either mechanism fails them.

**Unmappable characters (2026-11-17, rule 4).** pdfdrill 660ea83c writes U+FFFD for a glyph it cannot name, and
the whole line was NOT_COMPILED: 6 of 30 lines on lib:3c16fac66fdd p370.
- A character pdflatex reports it cannot set ("Unicode character ... (U+XXXX) not set up") is now dropped from
  every snippet, and the run repeats. U+FFFD is dropped from the start.
- The line compiles and its other glyphs pair. The page's glyph there stays unpaired original ink, counted once.
- JUDGE1 `unmappable` counts the dropped occurrences, and `D U+XXXX dropped` names each character found this way.
- lib:3c16fac66fdd p370 (ours): 30 lines, 0 not compiled, unmappable 6, 1517 of 1546 glyphs paired.
- Tests (JudgeUnmappable): "4\ufffd" for "42" pairs the rest of the line, with the page's "2" unpaired; a Cyrillic
  letter is dropped through pdflatex's own error. Removing the error path fails them. The static U+FFFD entry is
  an equivalent mutant: pdflatex reports U+FFFD too, so it only saves a pass.

**Rule ink in formula lines (coordinator's decision, 2026-11-17).** The judge measured glyphs only, so a reading
that dropped an overline, fraction bar or radical vinculum passed clean. Formula lines are those of type
math/equation or with inline maths in their text.
- **Page rules:** the page's ink that none of the page's glyph quads covers.
- **Rendered rules:** the rendering's ink that no glyph covers. A paired glyph's cover is its partner's page quad
  mapped back by that pair's own offset: TeX's M quad reaches up over an `\overline`, and the page's does not.
- **What counts as a rule:** horizontal, >= 8 px long, >= 3x as long as thick, at most 6 px thick (400-dpi grid).
  It stands free: at most 30% of its pixels border glyph ink, so a glyph edge outside its quad is not one. On
  inline-maths lines it must lie over a maths-font glyph in x, so a footnote rule over a `^1` line is not one.
- **Registration:** each rendered rule moves into the page's frame by the offset of the nearest paired glyph in x.
  Displayed maths is spaced differently, so one offset per line misplaced its parts.
- **Ownership:** a page rule belongs to one line: the box that holds its centre, else the line of the glyph under
  it (an overline above a tight box), else the nearest box. The scan window reaches 0.6 box heights above and below.
- **Accents:** a page rule over an accent already measured on ink (`\bar` over a drawn `\overline`) is that accent's
  partner and is skipped.
- **Scoring:** a page rule less than half explained by rendered rule ink within 2 px is MISSING (`R L<i> missing`).
  A rendered rule with no partner is INVENTED. JUDGE1 gains `rules_a`, `rules_missing` and `rules_invented`; how
  they enter the residual is the board's call.
- **Results.** 040123 p2: G rows unchanged, rules 0/0/0. Board 2103.01507 p118: MathPix 0 page rules (its overlines
  are measured as accents on ink); ours 26 page rules, 0 missing, 0 invented. ours' "4/7" is not in the current
  ours or MathPix reading of p118.
- **Tests:**
  - JudgeRuleInk: `\overline{M}` read as M is missing, read as `\overline{M}` clean; fraction bar clean;
    dropped vinculum missing; invented overline; text lines never examined.
  - JudgeRuleOwner: the next line's overline under tight boxes.
  - JudgeRuleNotMaths: footnote rule.
  - Removing the call, the ownership or the maths filter fails them.

**T1 snippet encoding (2026-11-17, rule 4; found by pdfdrill-a2 on lib:c9daf79960c3 p68).** The snippet preamble
now has `\usepackage[T1]{fontenc}`.
- Why: in OT1, `\guillemetright` and `\TH` are unavailable (3 lines did not compile), and an OT1 `\~N` is a tilde
  glyph over an N where the page has one composed glyph.
- Effect on 040123 p2 (Times, MathPix):
  - flags unchanged, 176 of 2857 paired (166 style, 10 glyph);
  - the scored solid residual sums to 15269 against 15292 (-23, -0.15%);
  - the unscored raw XOR rises 11% on 9 of 43 lines (sub-pixel position changes of some glyphs).
  - The G rows therefore differ in xor/solid values, not in pairs or flags.
- The planted CM test is unchanged: 0 flags clean, 7 of 8 plants caught, e->c still the thin-stroke miss. Under T1,
  CM renders as the EC fonts.
- Test (JudgeT1): a T1 page with guillemets, a thorn and composed Ñ pairs with 0 flags, 0 unpaired, 0 not
  compiled. Without the T1 line it fails.

**Glyph rasteriser route (rule-6 step 7, scratch, 2026-11-17).** A's and B's glyphs come from their embedded
Type 1 programs (`mutool extract`, U9 type1 -> charstring -> scan at 400 dpi, both at A's fractional origin), with no
8x page render. On 040123 p2 (Type 1 only), against the 8x route: flags agree on 2856 of 2857 glyphs, and all 12 of
12 plants are flagged. Time: font extract and parse 0.14 s, stext 0.13 s, raster and compare 2.68 s (Python), plus a
400 dpi page render for the ink that is not glyphs, 0.08 s. That is about 3 s against the route above's 7.5 to 22 s.
In the library sample (299 documents, pp. 1-3), 72% of documents use only Type 1 and Type 1C fonts.

**Glyph-raster route in C (2026-11-17, `inkcmp-judge --route glyph`, opt-in).** `inkcmp glyphs` (glyphs.c: U9's
Type 1 parser and charstrings ported operation for operation, a CFF/Type 2 reader, scan.py's raster, the per-pair
score) and `inkcmp rules` (rules.c: rule_ink's pixel stage). The Python keeps the text side (pdflatex, stext, the
pairing). Glyph names, origins and matrices come from `mutool trace`; neighbours' glyphs in a pair's window are added
on both sides; an A glyph without an outline (no program, Type 3, an OCR layer over a scan) is the page's 400-dpi ink.
Oracles: C = U9 Python on 1324 TeX placements; CFF = Type 1 on 370; C = fontTools on all 5192 glyphs of the 109 board
CFF fonts (scratch); `inkcmp rules` = rule_pixels; the planted CM page flags the same glyphs on both routes.
Found on the way (rule 4, both fixed in the render route too): poppler rendered the MediaBox while stext is CropBox
(lib_d68e0271bd4d p334 flagged 1374 of 1380 glyphs; 1096 after); and poppler/Ghostscript place glyphs up to 0.75 px
left of mutool's origins at the end of a long snippet line (1511.08771 p2709, line 11), which the render route,
sampling poppler pixels at mutool origins, reads as residual.
Board, 30 pages, MathPix column, against the render route (CropBox fixed):
- text side (lines, glyphs, unpaired A/B, a_unpaired, b_unpaired, not compiled, accents on ink): equal on 30 of 30;
- flags: 50235 of 50671 pairs agree (99.14%); 17 pages >= 99.8%; lowest 1511.08771 92.7% (the drift), lib_6d90 93.0%;
- board residual (findings + unpaired) / glyphs: within 0.01 on 19 of 22 judged pages; outside: 1511.08771 p2709
  (-0.068), lib_d68e0271bd4d p334 (-0.021), BH1-9add65ca p113 (-0.014, an OCR layer over a scan: A is page ink);
- rules: rules_a/missing equal except BH1 (OCR layer); rules_invented differs on 6 pages;
- time: 6-231 s -> 0.9-1.9 s per page; median 1.05 s in process (load ~5), CLI 1.50 s wall at load 8-11, CPU 1.98 s.
The drift's cause (rule 4, fixed in both routes, `inkdrill/textpos.py`): MuPDF keeps /Widths as whole
thousandths of an em (496.9 -> 497) and places glyphs with them; poppler and Ghostscript use the exact widths. On
1511.08771's snippet page 12 mutool stands 0.122 pt right of /Widths at the last glyph, exactly what poppler and
Ghostscript draw. The judge now interprets each page's text operators with the exact widths and moves stext and
trace origins there (frame fitted to the glyphs after each absolute positioning; a page it cannot follow keeps
mutool's origins: on the board, the three OCR-layer pages BH1, BH3, lib_025faeafae2f). 1511.08771: render route
1716 -> 1665 flags, glyph route unchanged (it was consistent with itself); the remaining 138 render-only flags are
CMR10 against Fraktur parentheses (a style pair) at solid 7-12 against 1-6, rasteriser sampling on different
shapes.
Gate as set ("same findings", median <= 1 s): the findings part corrected -- exact equality cannot hold by
construction (the render route measures window ink at poppler positions); the time part FAILS.

**Rule 6, the judge's time (2026-11-17, before any several-day step).** State: glyph route, board's 42 judge jobs,
batch, 1.6-1.7 CPU s/page (load 9-16); 4 processes in parallel 1.45 pages/s (the minimum, 1 page/s on 4 cores, holds;
the target, 1 CPU s/page, does not). CPU of a median page: pdflatex 0.6, Python 0.6, inkcmp 0.4, mutool 0.3, poppler 0.2.
1. What others do (from knowledge, figures not re-checked): CDM (Character Detection Matching, 2024) renders both the
   predicted and the reference formula with LaTeX and matches detected characters (F1); im2latex scoring (Deng et al.
   2017) renders with pdflatex and compares images; OmniDocBench and olmOCR-bench score text by normalised edit
   distance, formulas by CDM, tables by TEDS -- none judges a page by its own ink without typesetting the reading
   again; MathPix publishes edit-distance numbers against reference text. All that render use TeX, at seconds per
   formula, not per page.
2. Alternative A (coordinator's): set the reading without pdflatex, with the page's own embedded programs (U9 has the
   outlines): each reading character -> the page font's glyph for it (ToUnicode/encoding reversed), advanced by
   /Widths, from the line's first glyph origin. Mechanism: equal characters give the page's own glyph at the page's
   own advance, so the XOR is exactly 0 there; a wrong character gives another glyph of the same font.
3. Its limit, measured now: formula lines are 21% of the lines (436 of 2115, MathPix) but carry 59% of the flags (6224
   of 10501 flagged pairs); maths needs TeX's layout, so pdflatex stays on 22 of 30 pages (21 of 24 for ours) unless
   maths is set too. And style findings (lost italic/bold) need a font the page may not embed.
4. Alternative B: the text side (pairing, owners, origins, rules) in C, beside inkcmp glyphs: Python 0.6 -> ~0.05.
5. Alternative C: pdflatex kept, run once per board run for all pages (the batch does this per preamble group);
   its content work, not start-up, is what remains (0.4-0.6 per page at load).
6. Cheapest experiment for A, hours: on the 8 MathPix board pages without formula lines, set the text lines from the
   page's fonts in Python + inkcmp glyphs and compare findings with the pdflatex route (flags, unpaired, style);
   wrong if findings differ on more than 1% of pairs or the setter needs more than 0.1 CPU s/page.
7. Cheapest experiment for B: port the pairing (difflib) alone and time it; wrong if Python's share does not fall by
   at least half.
8. Expected board change: none in the residual column (same findings), seconds per page -0.4 (A, text pages only),
   -0.5 (B, every page).
9. Order proposed: B first (every page, no semantic change), A only if B leaves the target missed on text pages.
10. Not done yet: any of them.

**Rule-6 experiments, measured (2026-11-17).**
- B (the pairing in C): decided without code. The pairing (difflib) costs 0.008-0.021 s of a page's 0.6-1.4 s of
  Python (lib_c9daf p68, 1805.01788 p3); porting it cannot halve Python's share. The rest of the Python is spread
  over stext parsing, origin lookups, job formatting and the textpos interpreter: "the text side in C" is the judge
  rewritten, not a port of one step.
- A (`tools/judge_setter.py`: the reading's text lines set in the page's own regular font program, with the page's
  own traced advances and kerning, through the unchanged judge): on the 6 judged MathPix pages without formula lines,
  flags agree with the pdflatex glyph route on 15921 of 15954 pairs (99.79%); setter 0.02-0.07 CPU s/page. Where they
  differ the setter is right more often than not: pdflatex substitutes Nimbus for the page's Times-Roman (`l` at
  xor 270 on lib_88d76967110e p170, 0 here). Its limit is the subset: a reading character the page never printed in
  that font has no glyph -- 578 of 1381 on lib_d68e0271bd4d p334 (code in CMTT that MathPix read as plain text), 1-11
  on three others -- and becomes unpaired (lib_d68e residual 0.778 -> 0.836). And maths still needs pdflatex on 22 of
  30 board pages.
- So neither reaches 1 CPU s/page on the board's median page: B's port is a rewrite, A removes pdflatex on text-only
  pages only (about 1 in 4) and needs a fallback (the TeX tree's Type 1 of the same font) for subset gaps.

**The thin-stroke miss, closed on the glyph route (2026-11-17).** e -> c at 10 pt reaches solid 4 (the crossbar is
2-3 px at 400 dpi), below 7; a lower solid or largest-piece threshold is no way out: on the board's glyph route,
pairs of one glyph name reach piece >= 23 (e -> c's) in 2.6% (1013 of 39230 unflagged). The measure that separates
them is topology, not area: `inkcmp glyphs` now reports the holes of each side's own glyph raster (4-connected white
regions enclosed by its ink, before any neighbour is added; >= 3 px), and the glyph route flags a pair whose counts
differ. Measured on the 30 board pages (MathPix and ours, glyph route, pdflatex), 89131 pairs of one glyph name:
counted from 1 px, 77 differ without a flag (raster pinholes where an arm meets a stem, mostly r); from 3 px, none.
On different glyphs it adds 4 flags (f against the ligature fl). The planted CM page now flags every plant on the
glyph route (test_every_plant_is_flagged passes there); the render route has no outlines and keeps the miss.
Oracle for the count: U9's nest() on the Python raster, 1056 placements (tests-c G5).

**Rule 6, inkcmp lines' figure step (2026-11-17; T-0154 test D: 0 of 0864's 6 MathPix figures come out whole).**
1. What others do (from knowledge, not re-checked): trained detectors (YOLO / DocLayout-YOLO, LayoutLMv3 on DocLayNet)
   predict one box per figure from pixels -- figure/picture AP about 0.8 on DocLayNet -- having learnt that axes,
   curves and labels belong together; pdfplumber exposes the PDF's lines, rects and curves but does not group them;
   PyMuPDF's `cluster_drawings` joins vector paths by distance into figure rectangles; pdfminer reports a form
   XObject as one LTFigure. None of them separates a figure from text by white space alone, which is what inkcmp does.
2. Idea: on a born-digital page, group the PDF's own drawn paths (stroke/fill, not clip) by distance, then attach the
   glyphs that lie within the same distance (labels, tick numbers); ink decides only where there are no paths.
3. Mechanism: the paths of one figure are drawn together and lie close, whatever white space separates its parts;
   body text has no paths, so it is not swept in unless the label attachment runs away.
4. Cheapest experiment, run (`tools/lines-audit/vecfig_0864.py`, 0864 against MathPix's 6 figures, IoU):
   tolerance 4 pt: 2 of 6 >= 0.5; 8 pt: 2; 12 pt: 4 (p1 chart 0.92, p3 diagram 0.96 -- whole, where inkcmp cuts it
   at white space -- p4 0.59 and 0.60); 20 pt: 2 (label attachment swallows body text).
5. Not reached: the p3 figure drawn with glyphs only (no path at all), and the p4 figure MathPix gives as one box over
   two panels (the paths make two clusters).
6. So the idea holds where figures are vector drawings, and its open parts are named: label attachment needs a stop
   (a glyph run that is a text line -- inkcmp's own line boxes -- is not a label), and glyph-only or raster figures
   stay with the ink route.
7. Next experiment, hours: label attachment bounded by inkcmp's line boxes (a line wider than 1/3 of the cluster is
   body text); gate: >= 5 of 6 at IoU >= 0.5 on 0864 without a figure swallowing a body line, then the same on 1805.01788
   and 2312.11532 before any C.
8. Board change: none directly (inkcmp lines is the Gemma inklines arm's line step, not the judge); T-0154 D turns green.

**Step 2, measured (2026-11-17, `tools/lines-audit/vecfig.py <doc> 12`; gate: >= 5/6 on 0864 with no body line
swallowed, then 1805.01788 and 2312.11532).** Candidates: the PDF's drawn paths clustered at 12 pt, AND its placed
images (`fill_image`); panels side by side in one row are one figure unless each has a text line of its own just
under it (a sub-caption: MathPix keeps those apart); labels are inkcmp's own line boxes within 12 pt, never one wider
than a third of the figure (a body line). Against MathPix's figure regions (IoU >= 0.5), body lines swallowed
(MathPix text lines outside every figure and caption whose centre falls in one):

| document | figures matched | swallowed | the misses |
|---|---|---|---|
| 0864 | 5 of 6 | 0 | p3 drawn with glyphs only |
| 1805.01788 | 16 of 16 | 0 | -- (14 are images: before images 0 of 16) |
| 2312.11532 | 6 of 8 | 0 | p3, p4: text figures (framed text, 3 rules, no drawing) |

Attempts on the way, each measured on the same pages: labels glyph by glyph (12 pt: 4/6 on 0864, at 20 pt half a page
swallowed); labels as line boxes bounded by width (3/6, 0 swallowed: the p4 panels stayed apart); panels joined in
a row (5/6 on 0864, but 4/16 and 27 swallowed on 1805.01788's sub-captioned image grid); the sub-caption exception
(the table above).
What this route cannot reach (they need the ink route or a learned detector): figures drawn with glyphs only (0864
p3), text figures whose only drawing is a few rules (2312.11532 p3, p4), and every scan (no paths, no placed vector
drawing -- a scan page is one image). Next: the same three documents through inkcmp lines with this as its figure
source on born-digital pages, so T-0154 D is measured on inkcmp's own output, then the C port.

**Held out, gate FAILED (2026-11-17; coordinator's gate: >= 80% whole, 0 body lines swallowed).** `tools/lines-audit/
vecfig_set.py audit-confirm-set.tsv 20` -- the first 20 rows of the confirm set (seed 9002, never used for figures)
whose MathPix page has a diagram or chart, the rule fixed before the run: 18 of 28 figures whole (64%), 17 body lines
swallowed. My selection let one scan in (lib:651638b87560 p4, a page-size image and an OCR layer); without it 18 of 26
(69%). The failures by cause:
- labels swallowing body text (2 pages, 17 lines): 1610.09935 p1 -- a filled background panel behind the figure widens
  the cluster and the narrow author-block lines beside it pass the width bound; 2410.19056v1 p2 -- a rule-framed text
  box (a prompt) is a cluster whose labels grow past MathPix's figure. The width bound alone does not tell a label
  from a short body line.
- no drawing at all (2 pages, 3 figures): 2303.13542v1 p7, lib:ba6e286cc422 p2 -- the whole page is one text object,
  its figures drawn with glyphs (Type 3): the known glyph-only gap, now seen on held-out pages.
- partly found (marx19a p7, entropy-23-01195-v2 p7, lib:6060cf21fa3a p4): not yet looked at.
So the sub-caption and width rules were fitted to the three development documents; it is not inkcmp's figure source.

**Held out, attempt 2, gate FAILED on swallowing (2026-11-17).** Rules fixed and committed before the run (9cbeb75):
a label is an unclaimed line box (no line of a text block: a neighbour above or below with nearly the same left
edge); framed text (<= 6 paths, >= 3 text lines inside, no image) is not a figure. Development documents: 26 of 30,
0 swallowed. The confirm set's 20 figure pages being used up by attempt 1, a fresh set was drawn and committed first
(`figdraw.py`, seed 9003: 20 born-digital pages with MathPix figures, no document of the board, held-out 1-4, the
audit sets or the development documents). Result (`vecfig_set.py figure-set-9003.tsv 20 --born-digital --framed`):
18 of 22 figures whole (82%: passes), 20 body lines swallowed on 4 pages (fails). Causes:
- 2306.02572 p12 (7 lines): three page-wide shaded text boxes -- framed text with more paths than the framed rule allows;
- 1706.08746 p2 (7 lines): text set as images (MathPix reads them as text): out of reach of a vector route;
- CM2526_exercises_08 p1 (5 lines): a header logo image and the page-wide rule under it make one figure with the
  header lines; 1807.03656 p4 (1 line).

**Held out, attempt 3 (the last vector-only one), gate FAILED (2026-11-17).** Fixed and committed before the run
(bbdc681): a cluster with no image whose area is >= 50% text lines is text (0.35 cost 2 development figures; 0.5 keeps
26 of 30); a small image at the top of the page is a page element. Fresh set `figure-set-9004.tsv` (seed 9004,
excluding the 9003 set). Result: 13 of 24 figures whole (54%), 25 body lines swallowed (1809.09528 p5: 17 lines with a
figure and its caption; p1450-yosef p2: 8). Three held-out attempts failed, each on a different page kind; the idea
changes (coordinator, 2026-11-17): figure regions come from a learned layout detector on every page, and the PDF's
paths only refine its boxes. The vector harness stays (`vecfig.py`, `vecfig_set.py`, `figdraw.py`) as the record and
as the refinement's measure.

**Rule 6, the detector route for figure regions (2026-11-17; budget <= 0.3 CPU s/page, the loop's 1 page/s).**
1. What exists (from knowledge, figures not re-checked): DocLayout-YOLO (YOLOv10, DocStructBench weights; Gemma4's
   layout arm at 1024) reports about 0.79 mAP on DocStructBench at ~85 FPS on a GPU; PP-DocLayout-S / -M (PaddleX) are
   built for CPU (the S model in the tens of ms per page on a server CPU at about 0.70 mAP@0.5, M at about 0.75); any
   YOLO detector trades input size for speed roughly with its square. Gemma4's YOLO costs 6-7 s/page on CPU because it
   also runs a formula detector at 1888 px.
2. Idea: one detector pass at a small input size gives every page its figure regions (scans, glyph-only figures and
   images of text included, which the vector route could not reach); the PDF's paths only trim its boxes.
3. Cheapest experiment, run (`tools/lines-audit/detector_dly.py`: DocLayout-YOLO, figure class, the 12 pages with
   MathPix figures of the 3 development documents, IoU >= 0.5, ONE thread, PyTorch CPU):
   input 1024: 27/30 (90%) 4.19 CPU s/page; 768: 26/30 2.52; 640: 26/30 1.62; 512: 26/30 1.12; 416: 26/30 0.81;
   320: 28/30 (93%) 0.48; 256: 21/30 (70%) 0.39.
4. ONNX Runtime at a fixed 320 x 320 square (`detector_ort.py`): 0.40 CPU s/page but 20/30 (67%) -- the square
   letterbox is not what ultralytics feeds (a rectangle with minimal padding): the preprocessing, not the runtime.
5. So the quality holds down to 320 (93% on pages it was not tuned on, better than any vector attempt held out), and
   the speed misses the budget by 0.1-0.2 s: 0.40-0.48 against 0.3.
6. Next experiment, hours: the ONNX model with ultralytics' rectangular letterbox (a portrait page at 320 is about
   256 x 320, 20% fewer pixels) and int8 dynamic quantisation (onnxruntime's quantize_dynamic); gate: >= 90% on these
   12 pages at <= 0.3 CPU s/page, then the 40 held-out figure pages (seeds 9003, 9004) at >= 80% whole, 0 swallowed.
7. If that misses, PP-DocLayout-S is the next candidate (built for CPU); it needs PaddlePaddle, a dependency to name
   before it is added.
8. Board change: none directly; the figure source of inkcmp lines (the Gemma inklines arm), T-0154 D.

**Detector route, measured (2026-11-17).** ONNX exports of DocLayout-YOLO at a fixed portrait rectangle (as ultralytics
letterboxes a page: about 256 x 320 at 320), onnxruntime on ONE thread, the page shrunk with cv2 INTER_LINEAR as
ultralytics does (PIL's antialiased shrink found 14 of 30 figures instead of 28: the preprocessing, not the model).
Development (the 12 figure pages of 0864, 1805.01788, 2312.11532):
| model | figures | CPU s/page |
|---|---|---|
| 320 x 256 fp32 | 28/30 (93%) | 0.30-0.33 (load 6-12) |
| 320 x 256 int8 (dynamic) | 28/30 | 0.332 (ConvInteger is not faster here; 19.4 MB) |
| 288 x 224 fp32 | 27/30 (90%) | 0.270 |
Held out (`tools/lines-audit/detector_set.py`, figure-set-9003 and -9004, 40 pages, 46 MathPix figures):
| model | figures whole | body lines swallowed | CPU s/page |
|---|---|---|---|
| 288 x 224 | 34/46 (74%) | 14 | 0.240 |
| 320 x 256 | 36/46 (78%) | 11 (10 on 1809.09528 p5, where MathPix splits a figure of example questions into text) | 0.286 |
Neither passes the gate (>= 80%, 0 swallowed); 320 x 256 is the best pair.
Licence and weights: the `doclayout_yolo` and `ultralytics` code is AGPL-3.0 (package metadata); the weights' copy used
(pix2text's fork of juliozhao/DocLayout-YOLO-DocStructBench) states Apache-2.0 in its card -- the original card is not
in the local cache, so the original's licence is NOT verified. The run path above needs no AGPL code: an exported ONNX
graph, onnxruntime (MIT), OpenCV's resize (Apache-2.0), numpy; the export itself used the AGPL package once. Sizes:
the .pt 40.7 MB (sha256 9a2ee022...), ONNX fp32 75.3 MB, int8 19.4 MB: fp32 needs a fetch script with its sha256
(rule 7), int8 would fit in git.
Coordinator's ruling (2026-11-17): the run path (ONNX graph, onnxruntime, OpenCV, numpy) may go into inkdrill; the
AGPL package only in the one-time `tools/detector/export_onnx.py`, never vendored or linked; the weights' Apache-2.0
card beside `tools/detector/fetch_weights.sh` (`LICENSE-WEIGHTS.md`), which downloads the weights, checks their sha256,
exports, and checks the graph's sha256 (the export is byte-identical run to run; checked for torch 2.14.1, onnxruntime
1.30.0). fp32, not int8 (not faster).
Reference disagreement, counted in the gate: 1809.09528 p5 -- a figure made of example questions, which MathPix splits
into text lines; any figure source that keeps it whole "swallows" them (vector route 17, detector 10).

**(ii) vector refinement of the detector's boxes, developed on figure-set-9003 + -9004 (2026-11-17,
`tools/lines-audit/detfig.py`, one detector run and one vector run, every variant on the same 40 pages, 46 figures):**
| variant | figures whole | swallowed |
|---|---|---|
| detector alone (320 x 256) | 36 (78%) | 11 |
| + panels in a row merged (vecfig's rule) | 33 | 11 |
| + vector figures where the detector has none | 39 (85%) | 30 |
| ... only where the detector's other classes cover < 50% | 36 | 11 |
| + boxes cut to the drawing inside them | 36 | 11 |
Looked at by eye: the three "recovered" figures are two code listings (Yolat p15, conceptgemini p4) and a framed
formula block (New_Applications p18) that MathPix labels as diagrams; the 19 extra swallowed lines are framed text,
a page header with a logo and a news item in a grey box -- the vector route's old failure, unchanged. The row merge
joins figures MathPix keeps apart (2104.08926 p2, Chen p7). Trimming changes nothing. So no refinement step is taken:
the route measured on the fresh set is the detector alone, fixed here before the set is drawn. Misses looked at:
1807.03656 p4's one swallowed line is the title inside the screenshot (the detector keeps the whole image, MathPix cuts
its top); Milne-ANT p143's MathPix box cuts its diagram in half and takes the running header; paper-7 p2's "diagram"
is a block of formulas. All count in the gate.

**Fresh set, seed 9005 (`figure-set-9005.tsv`, 40 born-digital pages, 61 MathPix figures; drawn after the route was
fixed, dcd002e), the detector alone at 320 x 256, gate FAILED (2026-11-17):** 41 of 61 whole (67%), 26 body lines
swallowed, 0.310 CPU s/page (one thread, machine load 5-7). Looked at by eye:
- 10 of the 20 misses are code listings and prompts that MathPix labels diagram (2408.14717v1 p9: 4, 2404.04837v3 p9: 3,
  2606.17642v1 p16: 3); the detector calls them text, which is what our reading needs (they are read, not drawn).
  Without them: 41 of 51 (80%).
- 24 of the 26 swallowed lines are one detector error: 2304.03442 p1, the figure box runs up over the author block
  (detector y 366 against MathPix 804); e12s40 p1: 2.
- ajm-1154098926 p30: three panels side by side detected as one figure (IoU 0.23-0.31 each).
The gate counts all of these. Whether a code listing is a figure (MathPix: yes; this reading: text) is the coordinator's
call; it decides 13 points of this number.

**Side stamps, step 2a (T-0154, 2026-11-17; GLYPHDRILL3 b0b24bf, pinned).** The owner's case: on 2312.11532 p1 the
rotated arXiv stamp sits inside every left-column line box of both Gemma arms (x 64 instead of MathPix's 185).
inkcmp lines' own boxes never took it: the stamp is grey 127, lighter than the page's threshold (97; 2209.02970: 68),
so its ink was gone after step 1 -- and it was no record at all. The Gemma arms' x 64 comes from outside inkcmp lines
(the text layer they align to holds the stamp's characters merged into the lines: 2209.02970's pdfminer lines.json
starts 30 lines at 16 pt). Step 2a looks for a lane on the grey page (< 224) in the outer 12% of the width: the first
inked column run from the edge, <= 4 med wide, then white >= 1.5 med on the whole page height; its ink >= 30 med tall,
>= 8x its width, ink on >= 50% of its rows (stamps 74.5% / 78.7%; a line-number column, lib:9c3ed0f761c9 p2, 22.5%).
The lane's ink is erased (a dark stamp cannot join a line) and it is one `page_info` record with `rot 90` (read
bottom-to-top) or `rot 270`, from the densest column across the lane, which lies on the baseline's side (the
centroid said 270 on both stamps: capitals and digits pull it to the ascenders). INKLINES1 gains an optional
` rot N` after the box, on that record only; five-field readers (gd3-bands before b0b24bf, inklines_layout) are
unaffected. Red tests `tools/lines-audit/redtests_stamp.py` (S1 2312.11532 p1 against MathPix, S2 2209.02970 p1
against the text layer): before, the stamp is no record on either page (RED, RED; left edges green 40/40, 33/33);
after, one rotated record each at IoU >= 0.5, nothing else reaching into it, left edges unchanged -- exit 0. Every
other record on both pages is byte-identical. `tests-c/test_inkcmp_stamp.py`: each class fires (90, 270, right edge,
a dark stamp erased, none for line numbers or a plain page); four mutants (no erase, rotation constant, coverage
0.2, no gap check) each fail it.

**Figure step, listings row and the swallow attempt (2026-11-17, figure-set-9005, detector 320 x 256).** Listings
(the coordinator's row): a MathPix figure region >= 15% covered by READABLE text-layer words (>= 2 characters, >= 60%
ASCII letters or digits). The plain coverage did not separate: ajm-1154098926 p30's three graphs are drawn with
line-font glyphs and read 0.52-0.56 ("Ä", "??"); with readable words every listing looked at reads >= 0.17 (code,
prompts, an algorithm block), the highest figure 0.12 (11_Paper p1, photos beside text). 13 listings; figures
41 of 48 whole (85%), body lines swallowed 26 -- the gate still fails on the swallow.
The attempt (`detector_set.py --blocks`, one rule, fixed before the run): a detected figure keeps its tallest
y-interval free of lines of multi-line text blocks (inkcmp lines' text lines with a neighbour <= 1 lh above or below,
x-overlap >= 50%). Result: 22 of 48 (46%), swallowed 26 -- FAILS. It cuts 19 good figures, because the labels, legends
and speech bubbles inside a figure are stacked text lines too; and it does not reach 2304.03442 p1, whose author
block inkcmp lines types as `math` displays, four centred lines merged into one record (y 386-547 at 250 dpi) -- an
inkcmp lines defect of its own (centred short lines read as displays), now the next fix.

**Author blocks typed as maths: two ideas failed, nothing committed (2026-11-17).** Red test
`tools/lines-audit/redtests_authors.py` (every printed author line of MathPix's `authors` records has an inkcmp text
record at IoU >= 0.5, no math record inside): 2304.03442 p1 2 of 24 (6 math records), 1805.01788 p1 8 of 12 (1) --
RED, as committed. Cause: a centred author line is indented on both sides of the wider line near it, so step 6 types
it a display, and stacked displays merge (four author lines one box). Board check of each try: old against new
`inkcmp lines` on the 30 board pages with a MathPix reference, every changed record against MathPix's type there.
1. A row of >= 2 boxes, each >= 4 lh wide, >= 4 lh apart, is text (author columns: 5.4 lh apart on 1805.01788,
   8.5 lh on 2304.03442). Alone: both pages green, but 3 real displays on 1805.01788 p3 become text (a display
   beside a line of the other page column). Guards tried for that: any tall white between the pieces (author columns
   have it too: 2304 back to 2/24); step 3a's gutters only (2304.03442 has a 47.5 lh gutter through its author
   block and figure: 2/24); no piece a body line (>= 80% of its reference's width): 2304 23/24, 1805 12/12, and on
   the board one display on 1805.01788 p3 split by a paragraph's short last line in the other column.
2. A centred stack (>= 3 boxes <= 0.5 lh apart, centres within 1 lh) is text: 2304 23/24, 1805 8/12, and 42 board
   records changed, table cells and two displays on lib:17bb8765932c p30 among them. Fails.
Both patches are kept outside git (work/run-files). Alternatives, for the coordinator: (a) the layout detector that
already runs for figures has `plain text` and `isolate_formula` classes: a display candidate inside a `plain text`
box and in no `isolate_formula` box is text -- couples step 6 to the detector's boxes; (b) for born-digital pages the
text layer: a centred line whose characters are words is text -- inkcmp lines is ink-only, so this is a hint input;
(c) position: centred lines between the title and the first body line of page 1.

**Experiment (a), the layout detector as a typing hint (coordinator's pick, 2026-11-17).** Gate: both author red
pages green, and no MathPix display on the board becomes text. `tools/lines-audit/detector_hint.py` with the scratch
patch `detector_hint.patch` (step 6 reads INKCMP_HINT: a display candidate whose centre lies in a title / plain text /
abandon box and in no isolate_formula box is text, before displays merge):
- detector at 320 x 256 (the figure model): FAILS before the end-to-end run -- of the 53 inkcmp maths records that
  MathPix calls maths on the 30 board pages + 2 red pages, 15 sit in a plain-text box (2103.01507 p118: 7; lib:b21e554b9232
  p201: 5): at that size the detector does not see a display; 2304.03442's author lines lie in its figure box.
- detector at 640 x 512: PASSES -- 2304.03442 p1 24 of 24, 1805.01788 p1 12 of 12, 0 maths inside; on the board
  19 pages change, no display becomes text, two displays shed a line they had swallowed (IoU with MathPix
  0.65 -> 0.71, 0.32 -> 0.82); 57 records become text where MathPix has text, page_info, a table cell, a caption, a
  section header or nothing.
- Cost: the 640 x 512 graph is 3.6x the 320 x 256 one (3.06 against 0.84 CPU s/run on one thread at load 25; quiet,
  320 x 256 measured 0.24-0.31 s/page): about 1.0 CPU s/page, the whole of the 1 page/s loop. So the hint passes
  on quality and fails the budget; nothing is in lines.c.
- From C (the owner's C-reader target): onnxruntime's C API (MIT; libonnxruntime.so, a dependency to name) --
  `OrtGetApiBase()->GetApi(ORT_API_VERSION)`, `CreateEnv`, `CreateSessionOptions` + `SetIntraOpNumThreads(1)`,
  `CreateSession(model)`, `CreateTensorWithDataAsOrtValue` over the letterboxed float page [1,3,H,W], `Run`,
  `GetTensorMutableData` -> [1,300,6] boxes (x0 y0 x1 y1 score class). The preprocessing must be OpenCV's
  INTER_LINEAR shrink without antialiasing (PIL's antialiased shrink cost half the figures): a bilinear resample,
  half-pixel centres, about 40 lines of C, checked against cv2 on the dev pages. Inference cost is the runtime's
  (0.24-0.31 s at 320 x 256, ~1 s at 640 x 512); the resize and letterbox are milliseconds. One session per process,
  reused across pages (session creation ~0.3 s).

**Option (1) built: the hint on a document's page 1 (coordinator, 2026-11-17; GLYPHDRILL3 e218b97, pinned).**
Run path: `tools/detector/layout_hint.py <dly640x512.onnx> <pdf> [page]` (default page 1; title / plain text /
abandon -> `text`, isolate_formula -> `formula`, fractions of the page) -> `inkcmp lines --hint FILE` (lines
`page class x0 y0 x1 y1`, clamped to the page; an unknown class or a short line is refused, exit 2) ->
`ic_lines_hinted` in lines.c (`ic_lines` unchanged for GLYPHDRILL3's callers). `fetch_weights.sh` now also exports
the 640 x 512 graph and checks it (sha256 efe1580e...; byte-identical run to run). Gate, measured through that path
(`detector_hint.py ... --page1=30`): 2304.03442 p1 24 of 24, 1805.01788 p1 12 of 12 (`redtests_authors.py
--hint-model`, exit 0; without the hint 2/24 and 8/12); page 1 of 30 library documents with a MathPix display (seed
9006, board and red documents excluded): no display turned to text, 94 records now text where MathPix has text;
the 30 board pages are none of them page 1, and their output is byte-identical to the unhinted binary's (the
detector does not run there: per-page cost on pages 2+ unchanged). `tests-c/test_inkcmp_hint.py`: no hint -> the
centred line is a display; text hint -> text; text + formula -> maths; a hint for page 2 -> nothing; three malformed
files refused, an empty one accepted; three mutants (no retype, formula ignored, page ignored) each fail it.

**The 9005 swallow, re-measured (2026-11-17, load 7).** The figure route reads only the detector's figure boxes, so
the typing hint does not touch it: 320 x 256 still 41 of 48 whole, 26 swallowed (2304.03442 p1: 24), 0.345 s/page.
The 640 x 512 graph as the figure source: 40 of 48 whole (83%), 1 swallowed (e12s40 p1), 1.394 CPU s/page -- the
swallow nearly gone, at about 4x the cost. **Next option (2), waiting for the C reader's speed budget:** one 640 x 512
pass per page serving figures and typing (gate on 9005 would then be 83% whole, 1 swallowed: still short of 0).

**The cascade (coordinator, 2026-11-17; `detector_set.py --cascade= --board= [--trigger=figure]`, load 5-7).** The 320
x 256 pass on every page; where it finds a figure (or a table) box, the 640 x 512 pass runs and its figure boxes
replace the first's.
| trigger | 9005: whole | swallowed | 9005 CPU s/page | 640 pass on | board CPU s/page | 640 pass on |
|---|---|---|---|---|---|---|
| none (320 only) | 41/48 (85%) | 26 | 0.312 | - | - | - |
| figure or table | 40/48 (83%) | 1 | 1.347 | 34 of 40 | 0.654 | 8 of 30 |
| figure only | 40/48 (83%) | 1 | 1.320 | 33 of 40 | 0.470 | 4 of 30 |
Gate: 83% >= 80% met; swallowed 1, not 0 -- FAILS by one line: e12s40 p1, the chart's subtitle ("Tägliche Werte der
Monate, ...") printed inside the chart's drawn frame, kept by the detector, split off by MathPix. Budget (mean <= 0.6
CPU s/page): the board 0.470 with the figure-only trigger (a table alone needs no second pass: tables are not in the
figure rate), 0.654 with figure-or-table; 9005 is all figure pages by construction, so its 1.3 s is the cost of a
figure page, not of the loop. Note: 9005 is no longer held out -- the listing cut and the --blocks attempt were
measured on it -- so a pass would need a fresh seed.

**Held out, the cascade (figure trigger) on seed 9007, gate FAILED by one line (2026-11-17, load 6).** Fixed before
the draw: the frame rule in `detector_set.py` (d54885a: a body line inside its figure's own drawn frame -- a path or a
12 pt vecfig cluster hull covering >= 90% of a MathPix figure -- is part of the figure); on 9005 it changed nothing,
because e12s40 p1's subtitle sits in no drawn frame (its charts cluster per band, more than 12 pt apart). Set
`figure-set-9007.tsv` (21ff3ed; 40 pages, no overlap with 9003-9005). Result: 42 of 51 figures whole (82%), 1 body line
swallowed, 15 listings (3 boxed as figures); the 640 pass ran on 33 of 40; CPU 1.353 s/page on these figure pages,
**board 0.486 s/page (4 of 30 pages run 640)** -- whole-rate and budget met, swallow 1 not 0. The line: e12s42 p1,
the same yearbook series as e12s40, the same subtitle ("Tägliche Werte der Monate, ...") between the page title and
the chart, in no drawn frame. The exclusion is per document, so a series with one layout can recur across seeds.

**Coordinator's ruling on 9007 (2026-11-17): the gate counts the line; the cascade is NOT the default.** No subtitle
definition (that would tune the definition to the failures). `figdraw.py` draws by document series from now on
(416ffc3). The cascade is in inkcmp lines behind a flag, off by default (GLYPHDRILL3 9389ebf, pinned):
`tools/detector/figure_hint.py <dly320x256.onnx> <dly640x512.onnx> <pdf> [first [last]]` writes `n figure x0 y0 x1 y1`
lines; `inkcmp lines --hint FILE --figures hint` lets them replace step 5's ink figures; with `--figures ink` (the
default) figure lines are ignored and the output is byte-identical to no hint (`tests-c/test_inkcmp_hint.py` H6; two
mutants caught). Record of where each stands: **the held-out gate fails by one line** (seed 9007: 42 of 51 whole,
1 swallowed, board 0.486 CPU s/page); **the current ink figure step keeps 0 of 6 figures whole on 0864**
(`redtests_0864.py`: D RED), **the cascade 6 of 6** (`redtests_0864.py --figure-models M320 M640`: D green; L 40 of 40
either way). gemma4-ee may try it for the inklines arm's caption and figure boxes as an experiment, measured by
pagecheck. Option (2) (one 640 pass per page) still waits for the C reader's speed budget.

**Known gap (coordinator, 2026-11-17: listed, no work now).** Pages whose text is an invisible OCR layer over a
scan (board BH1-9add65ca p113, BH3 p91, lib:025faeafae2f p153) keep mutool's glyph origins: their text operators do
not follow textpos's interpreter (1200-2360 of their glyphs land > 1 pt from mutool's origin). How far mutool's
rounding moves their glyphs is not measured; their A side is the scan's ink (no font program), so the judge pairs
there at mutool's origins.

**Scan branch (named, not measured).** A scan has no text layer, so the glyph positions come from the original's ink
(GLYPHDRILL3 word boxes or blob centroids). Its noise floor has its own measurement before it gets a threshold.

### Unit 6 — findings (`inkcmp/findings.h`)

    INKCMP1 page <p> lh <lh> linesA <n> linesB <n> paired <n>
    pair <bx0> <by0> <bx1> <by1> <a-page> <ax0> <ay0> <ax1> <ay1> <dx> <dy> fp|nofp
    glyph <side A|B> <page> <x0> <y0> <x1> <y1> xor <px> pair <k>
    line <side A|B> <page> <x0> <y0> <x1> <y1> unpaired
    end <glyph findings> <line findings> residual_px <sum>

- Boxes are page px, half-open, of the side named. The pt boxes of blob/1 come with T-0150's writer.
- `residual_px` is the page's value in the board's judge residual column (ink px with no
  counterpart, unpaired lines included).
- F1 Every finding names a box that contains ink. F2 With A = B, the page reports no findings.

### Gate (three lines, rule 5)
- Test: 4 fresh documents past draw position 396 (at least 2 two-column), plus the five plant
  kinds recompiled into 2 of them.
- Pass:
  - every paired plant has a glyph finding at its place;
  - at most 1% of unchanged pairs have any finding;
  - A against A gives no finding.
- Board: the judge residual column gets its first values, `residual_px` per page.

## Unit 7 — lines (DRAFT, 2026-11-17): MathPix-shaped line geometry from ink, against YOLO

The owner's question (2026-11-17): can a reduced blob/white-space detector give the line geometry of a MathPix
lines.json faster than Gemma4's YOLO route, at the same accuracy?

    inkcmp lines [--threshold T] < pages.pgm        (one or more concatenated P5 pages, as gs -sOutputFile=%stdout)
    INKLINES1 page <n> <W> <H> threshold <t> lh <lh> m <m> lines <k>
    <text|math|equation_number|page_info|diagram> <x0> <y0> <x1> <y1>        (k rows, half-open page pixels)
    ...
    end

`lines.c` (GLYPHDRILL3 inkcmp/ since its 7941726; inkdrill pins it) (2026-11-17) is a port of the scratch prototype (`work/run-files/blob-lines/blob_lines.py`, PIL).
It equalled the prototype on all 5501 lines of the three documents below, and then took two measured changes,
marked "(C)" in the steps. Tests are in `tests-c/test_inkcmp_lines.py`: a pdflatex page against pdftotext's
boxes, where every type fires, and the same page under a gutter shadow and dust gives the same lines. Per page:

1. **Ink threshold, automatic per page.** Take the Otsu split t (paper against everything else) and the dark
   class's mean d. Ink is a pixel < (d + t)/2; a bilevel page uses 128. A grey shadow or fringe lies between the
   two and drops out.
2. **Specks and shadows, by 8-connected components.** Specks < 0.25 x the median component height go, so do
   components touching the left or right page edge (a gutter shadow's core), and so do components taller than
   half the page. (C) The prototype's earlier step, blanking columns in the outer 8% with > 50% ink, is removed.
   It changed nothing on Killing and 7 lines on Penev, and it cost Hilbert precision 0.857 -> 0.821.
3. **Rows.** `inkcmp blocks` (gd3_blocks) gives the line bands. Each band is cut at white column runs
   >= 1.5 lh into pieces, and each piece is tightened to its ink.
4. **Line height** m = the 20th percentile of the heights of pieces wider than 0.3 W. (The median failed: merged
   pairs raised it.) A piece taller than 1.6 m is cut at its least-ink row when that row holds < 25% of the
   peak ink, recursively. Pieces are clipped at the column's right edge + 0.5 lh, and specks < 0.4 m are dropped.
5. **Figures.** Components on a 4x reduced ink image that are > 3 m tall and > 4 m wide, not touching the edge,
   become `diagram`, and they absorb the pieces whose centres they hold.
6. **Types, v1** (measured on the held-out set below, and replaced by v2):
   - rows are pieces overlapping vertically;
   - `equation_number` is a narrow piece at either edge of the column;
   - `math` is a row indented on both sides of the page's median text column;
   - `page_info` is the first or last row in the outer 7%.

**v2 (2026-11-17, `inkcmp lines` now), developed on 90 pages drawn with drillgroup `scripts/board_draw.py`,
seeds 7101/7102/7103, excluding the board and held-out sets (`work/run-files/lines-dev/dev-*.tsv`).**
Steps 1, 3, 4 (except the clip) and 5 are unchanged.
- 2b **Thin rules are erased** before blocks:
  - horizontal ink runs >= 12 med and vertical ones >= 4 med (med = median component height), whose
    thickness at their middle is <= 0.5 med;
  - this covers table grids, frames around text and underlines;
  - a frame around text is no longer a figure, and a table's cell text stays.
- 4 **Clip** at the rightmost column's right edge: the median right end of pieces > 0.2 W wide that end in the
  right half, + 0.5 lh. (v1 took the median line end, which on a two-column page is the gutter.)
- 6 **One line per piece, column-agnostic:**
  - a piece is `math` when it is indented >= 1.5 lh on both sides of the widest piece that overlaps it in x
    within 10 lh above or below;
  - an `equation_number` is a piece <= 4 lh wide, >= 2 lh beside a display in its row;
  - pieces of a row then join, unless a vertical white separator of unit 3 (`ic_space`, defaults) lies in the
    gap: a gutter, or a table's column gap. Equation numbers and page_info never join;
  - `math` pieces that overlap in x and lie < 0.5 lh apart become one display.

The steps of v2, measured on the 90 development pages (recall / precision, all pages). Each row adds one step:

| version | maths | german | two_column | table | scan | all |
|---|---|---|---|---|---|---|
| v1 | 0.918 / 0.905 | 0.574 / 0.808 | 0.359 / 0.540 | 0.108 / 0.605 | 0.423 / 0.365 | 0.335 / 0.596 |
| + one line per piece, new clip | 0.870 / 0.709 | 0.570 / 0.613 | 0.903 / 0.784 | 0.633 / 0.835 | 0.639 / 0.392 | 0.713 / 0.689 |
| + join across non-separator gaps | 0.877 / 0.805 | 0.581 / 0.685 | 0.900 / 0.812 | 0.539 / 0.803 | 0.607 / 0.404 | 0.668 / 0.705 |
| + widest-neighbour reference | 0.892 / 0.835 | 0.586 / 0.726 | 0.882 / 0.839 | 0.567 / 0.824 | 0.598 / 0.401 | 0.677 / 0.725 |
| + thin rules erased (v2) | 0.893 / 0.841 | 0.744 / 0.759 | 0.881 / 0.781 | 0.688 / 0.656 | 0.613 / 0.510 | **0.746 / 0.689** |

Notes:
- The last row renders every page with the longer side capped at 3500 px, so scans with a 70-inch page box no
  longer take 12 s. That cap is part of why the scan figures rose.
- Erasing rules trades table precision for German and table recall. The F1 is about equal (0.707 against 0.700).
  Rules are kept, because frames around text are common in the German stratum.
- v2 on the single-column documents: Killing 0.932/0.892, Hilbert 0.866/0.818, Penev 0.843/0.786. That is slightly
  below v1 there (0.942/0.902, 0.859/0.857, 0.855/0.844); the price of not assuming one column.
- Time: median 117 ms per page, max 146 ms (3500 px cap), of which `ic_space` is about 40 ms.

**v2 on held-out 2** (drillgroup `results/heldout2-set.tsv`, f83e586, seed 20261118, 30 pages; it excludes the
board set, held-out 1 and the development draws). Measured once, with v2 frozen at d028c8a, rendered at 300 dpi
with the longer side at most 3500 px, and scored one to one at IoU >= 0.5:

| stratum (pages) | truth | ours | matched | recall | precision |
|---|---|---|---|---|---|
| maths (8) | 311 | 319 | 263 | 0.846 | 0.824 |
| german (5) | 174 | 195 | 140 | 0.805 | 0.718 |
| two_column (6) | 651 | 654 | 617 | 0.948 | 0.943 |
| table (5) | 671 | 464 | 410 | 0.611 | 0.884 |
| scan (6, reported apart) | 364 | 582 | 237 | 0.651 | 0.407 |
| born-digital (24) | 1807 | 1632 | 1430 | 0.791 | 0.876 |
| all (30) | 2171 | 2214 | 1667 | 0.768 | 0.753 |

Time: median 131 ms per page, max 148 ms.

**The YOLO route on held-out 2** (Gemma4 c974575, gemma_lines 1db2059 column-aware, `testpool/heldout2/*.sane.lines.json`,
read once). Scored with the same one-to-one scorer, my numbers equal gemma4-ee's. One scan page has no file
(Gemma's reading failed) and counts as 0 of its 75 lines.

| stratum | YOLO+Gemma | blob v2 (d028c8a) | gate (within 2 points or ahead) |
|---|---|---|---|
| maths | 0.939 / 0.933 | 0.846 / 0.824 | **fails** (-9.3 / -10.9) |
| german | 0.793 / 0.831 | 0.805 / 0.718 | **fails** on precision (-11.3) |
| two_column | 0.940 / 0.942 | 0.948 / 0.943 | passes |
| table | 0.379 / 0.462 | 0.611 / 0.884 | passes |
| scan | 0.283 / 0.360 | 0.651 / 0.407 | passes |
| all | 0.644 / 0.712 | 0.768 / 0.753 | ahead |

Time per page: YOLO + lines + sanitize 12.9 s, plus Gemma 83 s; blob v2 131 ms.

**Gate on held-out 2: failed** on maths and German. The cost of v2's column-agnostic typing on maths pages showed
on the development set too (v1 0.918/0.905 -> v2 0.893/0.841), and v2 does not win it back. The next version
works on that, on the development draws only.

**v3 (2026-11-17, `inkcmp lines` now)** answers held-out 2's failures on maths and German. It is developed on the
same 90 development pages only; the held-out sets are untouched. Changes from v2:
- An `equation_number` must also end within 1.5 lh of its reference line's right end, or start within 1.5 lh of its
  left end (the column edge, as in v1). v2 also took narrow parts of a display as numbers; on the dev maths pages
  that gave 47 false numbers, which then split their displays.
- A row that keeps >= 3 boxes after joining is a table row: its pieces are `text` and never merge into a display.
  Without this, a table column of cells typed `math` merged into one tall box.
- `ic_space` may return up to 1024 separators (default 64), so tables keep their column gaps.
- The clip uses the 80th percentile of right ends, not the median. On pages of short lines the median cut every
  equation number off (3 dev pages, 23 numbers).
- Tried and left out:
  - a page_info band (every piece in the outer 7-10%), which traded recall for precision one for one;
  - joining a list marker across a separator, which lost German and table recall.

Measured on the development set (90 pages, recall / precision):

| version | maths | german | two_column | table | scan | all |
|---|---|---|---|---|---|---|
| v2 | 0.893 / 0.841 | 0.744 / 0.759 | 0.881 / 0.781 | 0.688 / 0.656 | 0.613 / 0.510 | 0.746 / 0.689 |
| v3 | 0.913 / 0.899 | 0.747 / 0.780 | 0.883 / 0.815 | 0.716 / 0.676 | 0.622 / 0.544 | 0.763 / 0.718 |

v3 on the single-column documents: Killing 0.932/0.908, Hilbert 0.873/0.853, Penev 0.856/0.818 (v1:
0.942/0.902, 0.859/0.857, 0.855/0.844). L1 now has a second display, with two narrow parts far apart: exactly two
equation numbers and two displays. Allowing numbers anywhere fails it.

**v3 on held-out 3** (drillgroup `results/heldout3-set.tsv`, 8626323, seed 20261119, 30 pages; it excludes the
board set, held-out 1 and 2, and the development draws). Measured once, with v3 frozen at 5245a31:

| stratum (pages) | truth | ours | matched | recall | precision |
|---|---|---|---|---|---|
| maths (8) | 282 | 296 | 266 | 0.943 | 0.899 |
| german (5) | 368 | 272 | 258 | 0.701 | 0.949 |
| two_column (6) | 622 | 636 | 540 | 0.868 | 0.849 |
| table (5) | 750 | 397 | 281 | 0.375 | 0.708 |
| scan (6, reported apart) | 538 | 469 | 212 | 0.394 | 0.452 |
| born-digital (24) | 2022 | 1601 | 1345 | 0.665 | 0.840 |
| all (30) | 2560 | 2070 | 1557 | 0.608 | 0.752 |

Time: median 139 ms per page, max 353 ms. The YOLO route on these pages comes from gemma4-ee (frozen); the gate
waits for it.

**v4 (2026-11-17, `inkcmp lines` now)**, developed on the same 90 development pages; the held-out sets are untouched.
Changes from v3:
- **Rules.** A rule is a run >= 12 med (horizontal) or >= 4 med (vertical) of which at least half the positions
  are <= 0.5 med thick, with runs found on two-pixel strips.
  - v3 sampled the thickness at one point (in a first fix, three). In a ruled table, the crossings can sit exactly
    at the sample points: in L5's 8-row table all three samples hit them and measured 570 px, so the grid
    survived and the table became one `math` box.
  - A 1-2 px rule wanders between neighbouring pixel columns, which is why runs are found on two-pixel strips.
- **m**, the line height: only pieces taller than 0.8 med count. A surviving rule (3 px) was once m, and then every
  glyph was a figure: one dev page had 512 `diagram` boxes. A first guard, >= 0.4 lh, failed where blocks' lh is
  itself inflated (Penev recall 0.856 -> 0.838).
- **Clip.** It never cuts into the inner 90% of the page width. On a page of short lines the 80th percentile cut a
  full-width line in half (L5's first line).
- **Header and footer blocks.** The rows beyond the outermost white gap >= 3 lh that lie wholly in the outer 12% of
  the page are `page_info`, like MathPix's letterhead and footer blocks. The sweep: F 0.12/0.18, G 2/3; 0.12/3 lost
  the least recall.
- **Not done:** deskewing. The one skewed dev page (a curved receipt, about 20 degrees) also has degenerate MathPix
  boxes, so it is no basis for a decision.

| version | maths | german | two_column | table | scan | all |
|---|---|---|---|---|---|---|
| v3 | 0.913 / 0.899 | 0.747 / 0.780 | 0.883 / 0.815 | 0.716 / 0.676 | 0.622 / 0.544 | 0.763 / 0.718 |
| v4 | 0.919 / 0.899 | 0.749 / 0.778 | 0.882 / 0.819 | 0.741 / 0.799 | 0.626 / 0.559 | 0.775 / 0.774 |

Single-column documents: Killing 0.931/0.901, Hilbert 0.873/0.853, Penev 0.857/0.818. Time: median 132 ms, max
176 ms per page. New test L5: a pdflatex ruled table of eight rows, where all 24 single-word cells are their own
line, with no `math` and no `diagram`, and m stays at the text's line height. Requiring a rule to be thin at every
position fails it.

**The YOLO route on held-out 3** (Gemma4 f2b726f, gemma_lines 1db2059, `testpool/heldout3`, read once, rescored
one to one; my numbers equal gemma4-ee's and the coordinator's):

| stratum | YOLO+Gemma | blob v3 (input-corrected) | gate (within 2 points or ahead) |
|---|---|---|---|
| maths | 0.894 / 0.955 | 0.943 / 0.899 | **fails** on precision (-5.6) |
| german | 0.508 / 0.563 | 0.774 / 0.856 | passes |
| two_column | 0.867 / 0.936 | 0.868 / 0.849 | **fails** on precision (-8.7) |
| table | 0.203 / 0.230 | 0.375 / 0.708 | passes |
| scan | 0.177 / 0.196 | 0.394 / 0.452 | passes |
| all | 0.479 / 0.528 | 0.619 / 0.743 | ahead |

- The page reported apart, page A (no source PDF; both routes read the inspect render), matched lines:
  YOLO 46/84, blob v3 28/84 (1/84 as first measured, from report.pdf).
- Without that page, german is YOLO 0.496/0.534 against blob 0.905/0.973, and all is YOLO 0.476/0.524 against blob
  0.628/0.755.
- **v3 is closed: the gate fails on maths and two-column precision.**

**v4 on held-out 4** (drillgroup `results/heldout4-set.tsv`, fca0834, 86 pages from seeds 20261120/21/22; it
excludes the board set, held-out 1-3 and the development draws). Measured once, with v4 frozen at 0f26ea3:

| stratum (pages) | truth | ours | matched | recall | precision | dev (v4) |
|---|---|---|---|---|---|---|
| maths (24) | 910 | 936 | 807 | 0.887 | 0.862 | 0.919 / 0.899 |
| german (15) | 828 | 704 | 568 | 0.686 | 0.807 | 0.749 / 0.778 |
| two_column (18) | 1746 | 1693 | 1443 | 0.826 | 0.852 | 0.882 / 0.819 |
| table (15) | 1902 | 1553 | 1103 | 0.580 | 0.710 | 0.741 / 0.799 |
| scan (14, reported apart) | 709 | 855 | 400 | 0.564 | 0.468 | 0.626 / 0.559 |
| born-digital (72) | 5386 | 4886 | 3921 | 0.728 | 0.802 | 0.800 / 0.816 |
| all (86) | 6095 | 5741 | 4321 | 0.709 | 0.753 | 0.775 / 0.774 |

Time: median 142 ms per page, max 320 ms.
- Held-out recall is 3-16 points below dev recall, in every stratum. The dev figures are optimistic by about that much,
  and tables most of all.
- The YOLO route on these pages comes from gemma4-ee; the gate waits for it.

**The YOLO route on held-out 4** (Gemma4 ba6b443, gemma_lines 1db2059, `testpool/heldout4`, 86 pages, read once,
rescored one to one; equal to gemma4-ee's and the coordinator's numbers):

| stratum | YOLO+Gemma | blob v4 (input-corrected) | gate |
|---|---|---|---|
| maths | 0.903 / 0.851 | 0.887 / 0.862 | passes (within 2) |
| german | 0.597 / 0.690 | 0.708 / 0.805 | passes |
| two_column | 0.852 / 0.918 | 0.826 / 0.852 | **fails** (-2.6 / -6.6) |
| table | 0.264 / 0.282 | 0.580 / 0.710 | passes |
| scan | 0.485 / 0.446 | 0.564 / 0.468 | passes |
| all | 0.599 / 0.623 | 0.712 / 0.753 | ahead |

- The page reported apart, page B (inspect render for both routes), matched lines: YOLO 21/24, blob 18/24.
- Without that page: german YOLO 0.588/0.699 against blob 0.706/0.816; all 0.598/0.624 against 0.712/0.754.
- **v4 is closed.** The gate fails on two-column only.
- Line tuning stops here (the coordinator). Line IoU is a regression measure, and the board decides.

**Input correction for held-out 3 and 4 (2026-11-17).** In each set, one German page's folder has no source
PDF. The measurement runner took the folder's only other PDF, pdfdrill's `report.pdf`, and so measured a different
document.
- Pages: held-out 3 page A, read by v3; held-out 4 page B, read by v4.
- The runner no longer falls back to another PDF. Without `<folder>.pdf` it reads `inspect/pages/page-NNNN.png`,
  grey and resized to the MathPix page size, which is the image gemma4-ee's YOLO route used.
- The two pages were rerun with the frozen binaries (built from 5245a31 and 0f26ea3); the code did not change.
  The corrected numbers, with the originals beside them:

| | page: matched / truth (ours) | german | all |
|---|---|---|---|
| held-out 3 as measured | 1 / 84 (8) | 0.701 / 0.949 | 0.608 / 0.752 |
| held-out 3, corrected input | 28 / 84 (69) | 0.774 / 0.856 | 0.619 / 0.743 |
| held-out 4 as measured | 0 / 24 (8) | 0.686 / 0.807 | 0.709 / 0.753 |
| held-out 4, corrected input | 18 / 24 (32) | 0.708 / 0.805 | 0.712 / 0.753 |

In the comparison with YOLO these two pages are also reported apart.

**Second development set (2026-11-17).** It was drawn after held-out 4 showed the first development set 3-16
points optimistic.
- `work/run-files/lines-dev2/dev2.tsv`: seeds 7201/7202/7203, chained exclusions of the board, held-out 1-4 and
  the first development draws.
- Scan rows are dropped (the coordinator keeps the remaining scan documents for the next held-out), which leaves 64
  pages: maths 24, two-column 18, table 15, German 7.
- v4 measures 0.635 / 0.760 on it, below its held-out 4 result: a fresh set predicts held-out again.

**v5 (2026-11-17, `inkcmp lines` now)**, developed on the second development set:
- **Threshold.** A rendered page of few grey levels has a flat Otsu maximum: every split in the empty gap between ink
  and paper scores the same. v4 took the first one, which sat at the text's own grey (a table page of black rules
  and grey-35 text: threshold 30, and 2 lines out of 283). v5 takes the middle of the flat range.
- **Ruled cells.** Erased vertical rules that span a band and are >= 3 lh long are cell boundaries. Pieces end
  there, and pieces of a row never join across them. With shorter rules, Penev's scans lost precision 0.819 ->
  0.667, through brackets and tall strokes taken for rules.
- **Tried and not taken:** a smaller piece gap (1.0 or 0.7 lh) with narrower separators (0.6 or 0.4 lh). Table recall
  rose a little, but maths and two-column precision fell. Booktabs-style tables, separated by white space alone,
  need a table region first.

| version | set | maths | german | two_column | table | scan | all |
|---|---|---|---|---|---|---|---|
| v4 | dev2 (64) | 0.864 / 0.810 | 0.422 / 0.527 | 0.741 / 0.748 | 0.468 / 0.785 | - | 0.635 / 0.760 |
| v5 | dev2 (64) | 0.889 / 0.809 | 0.475 / 0.559 | 0.841 / 0.779 | 0.585 / 0.810 | - | 0.725 / 0.783 |
| v4 | dev1 (90) | 0.919 / 0.899 | 0.749 / 0.778 | 0.882 / 0.819 | 0.741 / 0.799 | 0.626 / 0.559 | 0.775 / 0.774 |
| v5 | dev1 (90) | 0.919 / 0.895 | 0.752 / 0.779 | 0.885 / 0.807 | 0.752 / 0.789 | 0.632 / 0.554 | 0.782 / 0.766 |

Single-column documents: Killing 0.930/0.894, Hilbert 0.873/0.853, Penev 0.860/0.817. Time: median about 170 ms,
max 380 ms per page; the machine was also running other work.

New tests:
- L6: a ruled table with 2 pt column separation; all 36 cells are lines. Taking the cut out of pieces fails it.
- L7: the L1 page in three grey levels (text 35, paper 255, a black frame) gives the same 12 text lines as in black
  and white. Taking the first Otsu maximum fails it (0 lines).

**v6, columns before lines (2026-11-17, `inkcmp lines` now; the owner: "go on with columns before lines").**
v4 failed held-out 4 on two-column only. On dev2 the largest miss class on two-column pages was "our box wider than
the truth line" (66). The cause: a gutter narrower than the piece gap (1.5 lh) and step 6's join separator (1 lh).
dev2 2110.13883 p8 has a 40 px gutter at lh 43 (0.93 lh); there gd3_blocks lines and pieces ran across both columns
and took the other column's offset baseline (29 of 87 lines matched).
- **Step 3a** finds gutters before any line is found:
  - a gutter is a unit 3 vertical separator, >= 0.75 lh wide and >= 10 lh tall, strictly inside the ink's x-range,
    with a column >= 10 lh wide on each side;
  - its ends move to the nearest white row within 1 lh;
  - the page is cut at the gutter ends into bands, and each band into cells at the middles of the gutters that
    cover it (neighbouring bands with the same cuts are one band);
  - gd3_blocks runs on each cell alone, at the page's lh;
  - step 6 also takes the gutters as join separators.
- Widths: 0.75 lh sits between a table's word gap (0.5 lh, dev2 2307.03122) and the narrowest real gutter
  (0.93 lh). With 1 lh the 2110 gutter is lost (52 matched instead of 72).
- The 10 lh column width keeps out a scanner bed's noise strip (dev1 a scan: 87 -> 162 boxes, 40
  matched either way) and the narrow columns of tables. Without it: dev1 all 0.784/0.748, dev2 0.743/0.789.
  Table cells are the table step's work (pdfdrill-a2), not this one's.
- **Tried and not taken:**
  - bridging gutter pieces less than 2 lh apart: it carried a "gutter" through whole text lines;
  - requiring ink within 2-4 lh on both sides of a gutter on >= 1/4 to 1/2 of its rows: this test was redundant
    beside the width test, equal or slightly worse on both sets, and is gone.

| version | set | maths | german | two_column | table | scan | all |
|---|---|---|---|---|---|---|---|
| v5 | dev2 (64) | 0.889 / 0.809 | 0.475 / 0.559 | 0.841 / 0.779 | 0.585 / 0.810 | - | 0.725 / 0.783 |
| v6 | dev2 (64) | 0.889 / 0.809 | 0.475 / 0.559 | 0.875 / 0.798 | 0.585 / 0.810 | - | 0.737 / 0.791 |
| v5 | dev1 (90) | 0.919 / 0.895 | 0.752 / 0.779 | 0.885 / 0.807 | 0.752 / 0.789 | 0.632 / 0.554 | 0.782 / 0.766 |
| v6 | dev1 (90) | 0.919 / 0.895 | 0.755 / 0.781 | 0.886 / 0.805 | 0.752 / 0.789 | 0.634 / 0.556 | 0.783 / 0.766 |
| v5 | held-out 4 (86) | 0.927 / 0.823 | 0.721 / 0.807 | 0.828 / 0.844 | 0.590 / 0.708 | 0.564 / 0.466 | 0.723 / 0.744 |
| v6 | held-out 4 (86) | 0.927 / 0.823 | 0.722 / 0.807 | 0.856 / 0.862 | 0.590 / 0.708 | 0.564 / 0.466 | 0.732 / 0.750 |

- Held-out 4 was measured before (v4, and YOLO). v5 was rerun on it from HEAD 5600508 so the column step's own
  share shows: it is the v5 -> v6 row. The page B inspect-render page is unchanged (18/24).
- **Against YOLO on held-out 4, two-column** (0.852 / 0.918): recall now passes (+0.4), precision still fails (-5.6).
  Every other stratum keeps v4's result against YOLO.
- Single-column documents: Killing 0.930/0.894 and Penev 0.860/0.817, unchanged; Hilbert 0.873/0.853 ->
  0.889/0.863.
- Time: held-out 4 median 117 -> 150 ms, max 147 -> 191 ms per page (the second unit 3 call).

New tests:
- L8: the L4 page with an 8 pt gutter at 10 pt type (0.88 lh). No line crosses it, and every pdftotext line is
  found (IoU >= 0.7). It fails when the cells are dropped (23 lines cross), when the gutters are not join separators
  (22), and when gutter ends are not moved to white rows.
- L9: a table of eight columns 2-4 lh wide and 0.8 lh apart; every box over it spans the table, as in v5. It fails
  without the 10 lh column width.

**v7 (2026-11-17, an audit chat; `inkcmp lines` now). Harness and sets: `tools/lines-audit/`.**

What the audit found, each seen on a page first:
- **The truth counts containers as lines.** A MathPix lines.json is a tree: `column`, `table`, `table_row`,
  `table_column`, and every node with `children_ids` (`list_item`, `abstract`, `footnote`, ...) hold other lines. The
  scorer counts all of them. No line finder can match a column box, so recall has a ceiling well below 1 (two-column
  pages: 66 `column` boxes in 30 pages; 1910.08395 p10 scores 56/78 raw and 56/56 on its leaves). Both routes carry
  the same handicap, so the comparison with YOLO stands; the absolute figures do not. `score.py` prints **raw** (the
  committed scorer) and **leaf** (containers dropped) side by side.
- **A dark page was read as ink** (Uebung12 p2: white text on black, 3 of 47 lines). Step 1b.
- **Gutters came back in pieces, or not at all.** Unit 3's cover keeps white rectangles by decreasing area over both
  classes and cuts a candidate where a kept one spans its width. Every paragraph gap that lines up in both columns is
  wider than the gutter and cut it (postscriptexamples23 p2: gutter y 294-2568, reported from 992). And step 3a's
  width test let any white rectangle beside a gutter veto it (the white in a figure, 26 px away).
- **Rows of one display were separate boxes**, and a matrix under a diagram's line was a "table".
- **Norm bars, determinant bars and tall brackets were table rules** and cut their display into cells.

Changes from v6:
- 1b **Polarity.** When more than half of the page is below the threshold, the grey values are inverted and the
  threshold is taken again.
- 2b **A vertical rule is a cell boundary only in a grid:** a horizontal rule must meet it. Others are still erased.
- 3a **Separators, tallest first** (`white_candidates`, `tall_white`). One scan gives every maximal white rectangle
  >= 0.75 lh wide and >= 8 lh tall. Candidates are taken by decreasing height; one is kept when it has ink within
  3 lh on each side in >= 1/5 of its rows (the two sides counted apart: two columns' lines need not share rows) and
  lies <= 20% inside those kept. Gutters: >= 10 lh tall; two side by side < 1 lh apart sharing 80% of the taller's rows
  are one (a speck in the gutter). The 10 lh column width is measured to the page edge, to kept gutters, and to
  candidates >= 80% as tall (a table's equal column gaps still veto each other, L9; a figure's short white does not).
- 6 **Join separators** are the same candidates >= 1 lh wide and >= 8 lh tall (sweep 4/6/8 x 1.0/1.25), plus: pieces
  >= 3 lh apart never join unless both are maths (sweep 2/3/4/6).
- 6 **Displays.** A piece is maths when indented >= 1.5 lh on both sides and either not left-anchored (its row's
  left indent >= 0.35 x the right one) or cut from a piece >= 1.4 m tall. Maths pieces that overlap in x and lie < 1 lh
  apart, or share rows < 3 lh apart, are one display; a text or maths piece whose centre lies in a display joins it.
- 6 **Table rows** (>= 3 boxes become text) need a horizontal rule above and one below within 30 lh, each over half
  the box's width. Without them the row stays maths (a matrix).
- **Speed.** The white scan ran twice at full resolution (73 of ~125 ms on a 6 Mpx page). It now runs once, on the
  run list reduced 2 x 2 when lh >= 16 px (10 ms; results equal the full-resolution scan's on the dev set). The rule
  search reads the page in memory order without a branch per pixel (30 -> 12 ms, boxes byte-identical on 111 pages).

Measured (recall / precision; raw = committed scorer, leaf = containers dropped). Pages rendered with poppler, not
Ghostscript. Only library documents whose PDF is in git could be rendered: 76 of the 176 held-out pages (3 scans).

| set | version | raw all | leaf all | leaf german | leaf maths | leaf table | leaf two_column | ms/page median |
|---|---|---|---|---|---|---|---|---|
| audit dev (111), developed on | v6 | 0.783 / 0.838 | 0.872 / 0.832 | 0.748 / 0.616 | 0.955 / 0.807 | 0.781 / 0.841 | 0.947 / 0.900 | 153 |
| | v7 | 0.817 / 0.875 | 0.915 / 0.873 | 0.865 / 0.772 | 0.961 / 0.856 | 0.854 / 0.882 | 0.966 / 0.917 | 79 |
| held-out 1-4, the 76 renderable pages; never developed on | YOLO+Gemma | 0.595 / 0.651 | 0.674 / 0.638 | 0.634 / 0.677 | 0.959 / 0.858 | 0.336 / 0.303 | 0.921 / 0.931 | 9800-18900 |
| | v6 | 0.716 / 0.809 | 0.823 / 0.806 | 0.795 / 0.668 | 0.967 / 0.888 | 0.688 / 0.774 | 0.925 / 0.876 | 158 |
| | v7 | 0.769 / 0.835 | 0.886 / 0.833 | 0.882 / 0.819 | 0.980 / 0.869 | 0.787 / 0.769 | 0.961 / 0.905 | 84 |
| audit confirm (85, no German, no scan); read after the code was frozen | v6 | 0.738 / 0.851 | 0.843 / 0.847 | - | 0.957 / 0.873 | 0.718 / 0.830 | 0.938 / 0.854 | 136 |
| | v7 | 0.753 / 0.865 | 0.862 / 0.863 | - | 0.965 / 0.892 | 0.738 / 0.839 | 0.960 / 0.874 | 77 |

- My YOLO scores equal gemma4-ee's per-page table on all 41 held-out 4 pages I could render (matched and box counts).
- Still behind YOLO: **two-column precision** (0.905 against 0.931 leaf; 0.906 against 0.932 raw). Maths precision is
  1 point ahead of YOLO and 2 points below v6 on the held-out pages.
- The dev gain (+4.3 / +4.1 leaf) is about twice the confirm gain (+1.9 / +1.6): the dev set held the dark page and
  the pages the gutter faults were found on.
- The confirm set was read twice: once before the L9 change to the column-width test (0.861 / 0.862), once after.
- Tried and not taken: column width 5 lh instead of 10 (dev leaf 0.922 / 0.875, table +1.2 recall; it contradicts L9);
  both-sides ink in 1/8 of the rows (dev 0.923 / 0.873; L1 fails).

New tests: L10 (the two-column page inverted gives the same 88 lines; committed code: 19) and L11 (an align block of
three rows is one display with three equation numbers; committed code: three displays).

**v7 re-measured here (2026-11-17, inkdrill CLI session; fast-forwarded main to it).** Ghostscript route
(`tools/lines-audit/gsrun.py`: gs pgmraw, crop box, 300 dpi, longer side <= 3500 px; a folder without its PDF uses its
inspect render), so all 176 held-out pages ran, 32 scans among them. Binaries built from 8fe82b8 and cf15e65.
Leaf recall / precision (raw in brackets for ALL):

| set | stratum | v6 | v7 |
|---|---|---|---|
| held-out 1-4 (176) | german (30) | 0.851 / 0.811 | 0.921 / 0.844 |
| | maths (48) | 0.961 / 0.850 | 0.969 / 0.852 |
| | scan (32) | 0.665 / 0.497 | 0.745 / 0.522 |
| | table (30) | 0.654 / 0.714 | 0.748 / 0.742 |
| | two_column (36) | 0.924 / 0.873 | 0.957 / 0.898 |
| | ALL | 0.808 / 0.758 (raw 0.705 / 0.764) | 0.866 / 0.778 (raw 0.753 / 0.782) |
| confirm (85) | maths (30) | 0.965 / 0.887 | 0.969 / 0.893 |
| | table (25) | 0.725 / 0.837 | 0.744 / 0.849 |
| | two_column (30) | 0.941 / 0.837 | 0.963 / 0.877 |
| | ALL | 0.848 / 0.845 (raw 0.742 / 0.848) | 0.866 / 0.869 (raw 0.758 / 0.872) |

inkcmp ms/page median: held-out v6 145 -> v7 82; confirm 155 -> 91. Gate (fixed before the run): v7 leaf ALL recall and
precision >= v6 on both sets, no stratum's precision > 2 points below v6, tests green: **holds** (every stratum's
precision rises, +0.2 to +4.0). 2110.13883 p8: the 3 text lines that crossed the gutter under v6 are 0 under v7.

One change at a time taken back out of v7 (leaf, held-out 1-4 ALL; v7 0.866 / 0.778):
- no polarity (1b): 0.860 / 0.772; one page differs (the dark German page: german 0.921/0.844 -> 0.876/0.795);
  confirm unchanged.
- full-resolution white scan instead of 2 x 2: 0.868 / 0.778, 20 of 176 pages differ (scan precision 0.522 -> 0.517,
  table 0.748/0.742 -> 0.755/0.746); confirm 7 pages differ, ALL 0.866/0.868; 106 ms instead of 81. The audit's
  "equal to the full-resolution scan" holds on its dev set, not here; the net is within 0.002.
- no ink-on-both-sides test (3a): 0.871 / 0.764, 75 pages differ: precision -1.4 (scan -3.1, two_column -0.9,
  german -1.6), recall +0.5; confirm 0.871 / 0.865.
- candidates by area instead of height (3a): 0.860 / 0.779, 28 pages differ: two_column recall 0.957 -> 0.950, table
  0.748 -> 0.736; confirm 0.855 / 0.867.

**ours+ink on the board (T-0148, 2026-11-17, scratch `work/run-files/board-ink/`).** The question: does
regrouping `pdfdrill glyphlines` lines by `inkcmp lines` boxes move the board's ours column? The gate: the ink
residual is lower on >= 4 of the 5 table rows, and no maths row is worse.
- **Attempt 1** (one-page extracts; re-cut lines rebuilt from text-layer characters): it failed. Table rows were
  3 lower and 2 equal, and 4 maths rows were worse, because re-cut display lines lost their LaTeX.
- **Attempt 2.** Maths/equation lines and lines with inline maths are never re-cut (variant B, chosen on dev2: maths
  rows worse 1/24, against 7/24 for maths/equation lines only).
  - Set-up: pdfdrill 27455713+ and judge db1e766, through board_run.py's own `row()`: three-page extracts, the
    judged page n, the corrected residual.
  - A first run is invalid: my harness's copy dropped `judged-page.txt`, so ours+ink was judged on page 1 of the
    extract. Rerun with a check that both columns judge the same page.
  - Table rows, residual (covered), ours -> ours+ink:
    - 1511.08771 p2709: 0.0186 (0.985) -> 0.0139 (0.987);
    - lib:d68e0271bd4d p334: 1.443 (0.119) -> 1.372 (0.083);
    - 2312.11532 p7: 0.537 (0.714) -> 0.157 (0.952), but CER 0.105 -> 0.286;
    - RE4B-DE p559 (FONT_UNMAPPED) and lib:025faeafae2f p153 (scan, NOT RUN): not measurable for either column.
  - Maths rows: none worse; lib:c57ac038ae5f p293 goes 0.2315 -> 0.2298, and the others are equal.
  - Cells matched against MathPix (IoU >= 0.5), ours -> ours+ink: 0 -> 2 of 33, 0 -> 0 of 155, 0 -> 10 of 356,
    1 -> 5 of 10, 5 -> 5 of 24. The regrouper splits a little, and it is not cell segmentation.
  - **Gate by its letter: FAIL.** 3 of 5 table rows are lower, 0 higher, and the other 2 cannot move for any
    reading. Maths: 0 worse.

Tests (`tests-c/test_inkcmp_lines.py`, against pdftotext's boxes):
- L1: every type fires; the drawn figure holds its label; the framed note's line is its own ink, not the frame.
- L2: a gutter shadow and dust change nothing.
- L3: two pages in one stream; a short second page is an error.
- L4: on a pdflatex two-column page, no text line crosses the gutter.
- Mutating rule removal fails L1, and dropping the separator check fails L4.

Scored against the MathPix lines.json. Recall and precision are at IoU >= 0.5, matched one to one, with
page_info left out of both. The YOLO route is Gemma4's lines.json (YOLO DocLayout + MFD + ink rows +
sanitize_lines), on the same page images.

| document (pages) | blob recall / precision | YOLO+Gemma (sane) recall / precision | role |
|---|---|---|---|
| Killing 1889 (48, bilevel scan) | 0.939 / 0.890 | 0.943 / 0.917 | developed on |
| Hilbert 1902 (10, grey scan, gutter shadow) | 0.859 / 0.812 | 0.876 / 0.912 | developed on |
| Penev thesis (88 pages from 22 4-up sheets), first run | **0.754 / 0.819** | 0.874 / 0.910 | held out until this run |
| Penev, after the line-height fix (step 4) | 0.855 / 0.827 | 0.874 / 0.910 | now developed on |
| **C, `inkcmp lines`:** Killing | 0.942 / 0.902 | 0.943 / 0.917 | developed on |
| C: Hilbert | 0.859 / 0.857 | 0.876 / 0.912 | developed on |
| C: Penev | 0.855 / 0.844 | 0.874 / 0.910 | developed on |

Time on this machine (16 cores, CPU):
- `inkcmp lines` (C): 19-49 ms per page (Penev, Hilbert, Killing; 1.2-5.6 Mpx), one process for the stream.
- blob prototype: 0.28 s per page for the whole process, Python and PIL, peak 64 MB. `inkcmp blocks` itself takes 9 ms. The
  Python component pass is most of the rest.
- YOLO: 4.9 s per page marginal plus 11 s model load, peak 1.8 GB, and that is before Gemma's OCR, which the YOLO
  route needs for its line boxes.

Still wrong (v1 text, kept for the record): list items "7. a+b" are split into an equation number and maths, where MathPix keeps one list_item.
Tables and tables of contents are not modelled (simple_cell, table_of_contents_* are missed). Figures in
halftone or with detached labels are only partly absorbed. The held-out test is drillgroup
`results/heldout-set.tsv` (30 pages with a MathPix lines.json, 6 of them scans; the coordinator, 2026-11-17). It
is measured once, with this C version (7c245b2), and nothing is tuned on it.

**Held-out result, 2026-11-17: gate failed.** Recall and precision are at IoU >= 0.5, one to one, against MathPix.
The pages are rendered by gs at 300 dpi (CropBox):

| stratum (pages) | truth | ours | matched | recall | precision |
|---|---|---|---|---|---|
| maths (8) | 286 | 300 | 271 | 0.948 | 0.903 |
| german (5) | 201 | 197 | 134 | 0.667 | 0.680 |
| two_column (6) | 534 | 354 | 217 | 0.406 | 0.613 |
| table (5) | 835 | 398 | 133 | 0.159 | 0.334 |
| scan (6) | 399 | 194 | 136 | 0.341 | 0.701 |
| all born-digital (24) | 1856 | 1249 | 755 | 0.407 | 0.604 |
| all (30) | 2255 | 1443 | 891 | 0.395 | 0.617 |

Time: `inkcmp lines` takes a median of 66 ms per page (process included). The maximum is 875 ms, on a large scan.

**The YOLO route on the same 30 pages** (Gemma4 e2c6117 `testpool/heldout30/*.sane.lines.json`: YOLO + Gemma +
lines + sanitize, read once). It is rescored with the same one-to-one scorer (recall / precision):

| stratum | YOLO+Gemma | blob v1 (7c245b2) |
|---|---|---|
| maths | 0.899 / 0.908 | 0.948 / 0.903 |
| german | 0.627 / 0.636 | 0.667 / 0.680 |
| two_column | 0.212 / 0.212 | 0.406 / 0.613 |
| table | 0.171 / 0.216 | 0.159 / 0.334 |
| scan | 0.313 / 0.322 | 0.341 / 0.701 |
| all | 0.339 / 0.370 | 0.395 / 0.617 |

Time per page: YOLO + lines + sanitize 9.5 s, plus Gemma 79 s on the iGPU; blob v1 66 ms.

**Gate as corrected by the coordinator (rule 5, 2026-11-17): passed.** The gate compares with YOLO on the same
pages, and blob v1 is within 2 points or ahead on every stratum; the closest is table recall at -1.2 points.
Neither route is good on two-column, table or scan pages, and the YOLO route has no column model (10 of its pages
fall back to rough boxes).

What it shows:
- The design is a single-column one, and it holds on single-column maths pages.
- Step 4's clip takes the column's right edge from the median line end. On a two-column page that is the left
  column's edge, so the right column is cut away.
- Tables: MathPix boxes each cell (simple_cell), and step 3 cuts only at gaps >= 1.5 lh.
- The YOLO route's numbers on this set are still to come (gemma4-ee).

The next version needs columns before lines (unit 3's white separators), developed on documents that are in
neither this set nor the board set.
