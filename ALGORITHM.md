# ALGORITHM.md

Five lines per C algorithm, written before its code (drillgroup contracts/code-doctrine.md, section 1).

## c/label/label.c: ink components (the scan judge's `components`)

1. Input: a 0xFF/0x00 mask, W x H. N is the mask's runs, maximal ink stretches of one row. Largest real value: a 600 dpi
   snippet set or a 300 dpi page, 29 Mpx, about 0.4 M runs (ibm50); the cost also reads every pixel once (memchr).
2. Algorithm: a run sweep with union-find. Each pair of consecutive rows is merged like two sorted lists, so the cost is
   O(pixels + N α(N)). One scan of the pixels; the run array grows by doubling.
3. Order: rows top to bottom, runs left to right. The two-row merge advances the run that ends first. Union keeps the lower
   run index as root, so a component's root is its first run in raster order.
4. Invariant: after rows 0..y, two runs share a root iff they are joined by an 8-connected chain inside rows 0..y. Each
   touching pair is counted as an edge exactly once, so per component cycles = edges - runs + 1 (nest's holes).
5. Edge cases (union, sort and sweep, growing array): an empty mask, no ink, one pixel, all ink; runs touching diagonally
   (lo = hi + 1) against a gap of one pixel; a U whose arms join at the foot, so the later root merges into the earlier;
   a ring (1), a figure eight (2); the same mask mirrored gives the mirrored result; the run array growing on exactly its
   capacity-th run; more components than the caller's capacity (refused, -2, never cut).

## c/warp/warp.c: the line warp (the scan judge's `warp_columns`)

1. Input: n rendered and m page column profiles, and per rendered column a window [lo, hi) of page columns. N is the
   window cells, the sum of hi - lo. Largest real value: a line of about 2500 columns, windows of about 40, 0.1 M cells.
2. Algorithm: dynamic time warping restricted to the windows (FastDTW's fine pass). It fills a cost table row by row and
   backtracks once. The cost is O(N + n + m).
3. Order: rows i ascending, columns j ascending within the window. A cell is reached from its diagonal, from the row
   above, or from its left neighbour, tested in that order with strict "<" (ties keep the earlier move).
4. Invariant: D[i][j] is the cheapest monotone path from (0,0) to (i,j) through window cells, or inf. The backtrack only
   follows moves into cells that are reached, so it ends at (0,0).
5. Edge cases (DP, geometry with a threshold): n = 1, m = 1; every window empty (the diagonal is kept); (0,0) outside the
   window (no path); an empty row between reached rows; equal costs (the tie order); a window outside [0, m) (refused, -2).

## c/warp/warp.c line_map: one line's column map (the scan judge's `line_map`, both warp passes)

1. Input: the rendered line (sw x H bytes) with its stretch xs (Wr page-scale columns, each a rendered column), and the
   page line (W x H bytes). N is the pixels, sw H + W H. Largest real value: a line of about 2500 x 60, 0.3 M pixels.
2. Algorithm: one row-major pass per grid for per-column count, first and last ink row; cell profiles from those
   (each column read once per cell it stands in); the coarse warp in cells of s columns within the band; the fine
   windows by projecting the coarse path's cells two cells wide; the fine warp. Cost O(N + Wr + W), with no search.
3. Order: rows top to bottom inside the column pass; cells left to right; the windows are filled in the order of
   the coarse path's cells and are a min/max per rendered column, so the order of path cells does not matter.
4. Invariant: every number is the Python `line_map`'s, operation for operation (integer counts, one division each),
   so the map is byte-identical to it; windows stay within [0, W).
5. Edge cases (geometry with a threshold, DP): Wr and W not multiples of s (a last short cell); a stretch that repeats
   rendered columns; a line with no ink at all, and all ink; a column inked only on its first or last row; a coarse
   path that leaves rendered rows unreached (their window (0,0)); s = 1.

## inkdrill/scanjudge.py disagreements: leave-one-out 1-NN over the page's own shapes (Python; sections 2-3 hold)

1. Input: the page's labelled components (one character set on them, SHAPE_MIN px tall and up), each a 12 x 12 bitmap
   and an aspect, in size bands. N is the labelled components, U the distinct bitmaps. Largest real values seen: an
   outside page with N = 5450, U = 454 (19.7 M pairs); an outside noisy scan with N = 3677, U = 3527 (8.3 M pairs,
   where the U^2 walk cost 3.0 s). Body text sits in two or three bands, so the pairs grow as N^2.
2. Algorithm: exact nearest neighbour in a vantage-point tree over the U distinct bitmaps (Hamming distance, a metric;
   median split, leaves of SHAPE_LEAF). Distance = Hamming + 20 |aspect difference|, at least its Hamming part, so a
   subtree is skipped when the triangle bound puts all of it farther in Hamming alone than the best found. Per
   (band, bitmap) and (character, band, bitmap): the aspects sorted, the two lowest ids at each, binary-searched.
   Per component: the nearest of any character; only if that carries another character, a second search for its own
   character bounded by that distance. Results memoised on what they depend on (prefix, band, bitmap, aspect, the
   component's rank among the two lowest ids at its own aspect, bound). Build O(U log U); query O(k log N), k the
   bitmaps the bound leaves; at most one query per distinct key.
3. Order: the nearer side of a vantage point is searched first (a smaller bound sooner); the result does not depend
   on the order, since every bitmap within the bound is visited and the minimum is over (distance, id).
4. Invariant: the result is the old full scan's, (distance, component id) minimal, the same float expression for the
   distance, the component itself left out, so ties fall to the lower id exactly as before. A finding is: nearest of
   another character, and no component of its own character at that distance or nearer.
5. Edge cases (table lookup, geometry with a threshold): a character set once in its bands (not judged); a component
   alone with its bitmap; several components at one aspect (the lowest id other than the query, by its rank); two
   aspects at equal distance on both sides; the query at the first or last aspect of a list; bands at the ends of the
   size range; every bitmap the same (one leaf); U above the leaf size (inner nodes); the nearest at exactly the
   bound, in the tree and in the own-character search; an own character at exactly the nearest's distance.

## inkdrill/scanjudge.py _judge_scan under judge_batch: one pdflatex run per preamble (Python; sections 2-3 hold)

1. Input: the batch's jobs (pages x readings); N the jobs, G the distinct preambles among them. Largest real value: the
   board's 130 scan jobs in 52 documents (2.5 jobs per document, three readings of a page).
2. Algorithm: each job asks for its lines' setting through the batch's compiler before any page work; the batch's
   first pass collects every request (`_Need`) and sets each preamble's lines in one pdflatex run (compile_group, as
   the glyph route); the second pass hands each job its part (pdf, failed, dropped, first page). The group's PDF is
   rendered at SNIP_DPI once, beside the PDF, and shared by its jobs (judge.memo). Cost: G pdflatex runs and G
   renders, where it was N of each.
3. Order: requests before page work, so the first pass renders no page; a job's line i is page first + i of its group.
4. Invariant: a job's judge.out is the one its own run writes, byte for byte (compile_group keeps each job's widths,
   pages and failures its own); alone (no batch), the PDF and its render stay in the job's folder as before.
5. Edge cases (state, table lookup): a job with no lines (no request, judged in the first pass); a group that does
   not come out page for page (each job set alone); a job whose lines all fail; a job that is alone in its group;
   jobs of one page (readings) and of several pages in one group; the memo cleared under memory pressure (rendered
   again).

## inkdrill/scanjudge.py _page_side and page_fit under judge_batch: once per page, not per job (Python; sections 2-3)

1. Input: the jobs of one page (its readings); N the jobs per page, at most 3 on the board (MathPix, Gemma4, ours).
2. Algorithm: what depends on the page alone (render at DPI, components, mask, sorted heights, letter height,
   text-like and picture components; the page fit to CM's t and n) is computed by the page's first job and kept in
   judge.memo under (tag, pdf, page); judge_batch's release drops it after the page's last job. Cost: one page side
   per page, where it was N.
3. Order: any; the side depends on nothing a job does.
4. Invariant: each job's judge.out is its own run's; no caller changes the shared lists or the mask (checked: no
   in-place write to A, the mask or text_like in scanjudge).
5. Edge cases (state): a page with one job; jobs of one page in a group with other pages; the memo cleared under
   memory pressure (computed again); a job alone (no batch: memo off, computed as before).

## inkdrill/scanjudge.py _shape_of: one 12 x 12 normalise per page component (Python; sections 2-3 hold)

1. Input: the page's components A and its mask; N the components normalised, up to every letter-sized one (page
   fit), about 7000 on a dense outside scan (lib:b27a5b097cad p17: 6930 rendered).
2. Algorithm: a dict per page, component index -> (12 x 12 bitmap, aspect), filled on first use by swaps, the shape
   test and page fit alike; under judge_batch the dict is kept with the page's side (judge.memo), so a page's other
   readings find their components done. Cost: one normalise per component per page, where it was one per use per
   job (up to three uses times three readings).
3. Order: any; an entry depends only on the component's box and the mask.
4. Invariant: the bitmap and aspect are the ones each caller computed before, by the same expression (classify.
   normalise of the box's rows; width over height, at least 1).
5. Edge cases (table lookup): a component used by one caller only (a labelled one taller than page fit's bound);
   one used by all three; a page with no letter-sized component; the dict shared by readings in either order.

## c/shape/shape.c: classify.normalise over many component boxes in one call (C; section 1 holds)

1. Input: the page mask (W x H bytes, non-zero is ink, at most 2^31 bytes) and n boxes (x0, y0, x1, y1), end
   exclusive, inside it; grid g with g*g <= 192 (12 on the scan path). Largest real value: n about 7000 boxes on a
   dense outside scan (lib:b27a5b097cad p17), one 2481 x 3507 mask.
2. Algorithm: per box, g x g cells with classify.normalise's integer bounds (each at least one pixel, clamped to the
   box); a cell is set at its first non-zero byte, row by row, the row scan stopping at the first ink. Cost: at most
   the box's area per box, about g*g probes on ink-dense boxes; no allocation.
3. Order: boxes in the caller's order; cells row-major, bit j*g + i, least significant first, in three 64-bit words.
4. Invariant: every bit equals classify.normalise's for the box's crop (tests-c/test_shape.py holds them equal);
   nothing outside a box is read.
5. Edge cases (geometry with a threshold): an empty box (w or h 0: no bit); boxes narrower or lower than g (cells
   repeat a column or row); a 1 x 1 box; ink only in the last row or column; all ink; a box at the mask's edges; a
   box outside the mask, or g*g over 192 (refused, -1, nothing written).

## inkdrill/scanjudge.py _read_json under judge_batch: a reading's lines.json decoded once per batch (Python; 2-3)

1. Input: the jobs' lines.json files; a book's reading is a few MB (lib:025faeafae2f: 476 pages, 0.51 s to decode).
2. Algorithm: judge.memo under ("scan-lines", path, None); judge_batch's release keeps it while a pending job names
   that file. Each job used to decode it twice (the collecting pass and the judging one). Cost: one decode per file.
3. Order: any.
4. Invariant: the decoded document is read only (leaves() filters, needs_preamble reads); each judge.out unchanged.
5. Edge cases (state): one job per file; several pages of one file; two files in one batch; the memo cleared under
   memory pressure (decoded again); no batch (memo off: decoded per job as before).

## inkdrill/texmath.py + latexmath.py: TeX's maths layout in TeX's integer arithmetic, without TeX (Python)

1. Input: a LaTeX maths source (inline or display), the CM maths TFMs from the installed TeX tree (kpse). Largest
   real value: a display line of about 120 tokens (outside pages); 1060 distinct fragments over the 73 open pages.
2. Algorithm: tex.web's own procedures, transcribed section by section (TFM scaling §571-575, hpack §649, vpack
   §668, mlist_to_hlist §719-767: make_ord, make_op, make_fraction, make_scripts, clean_box, rebox, spacing);
   latexmath builds the noads as TeX's math mode does (§1151-1194) for the LaTeX/amsmath commands it knows and
   refuses everything else. Cost: linear in the noads; each lig/kern lookup walks one char's program (bounded by
   the font). No pdfTeX source is used (owner rule on GPL code; the PDF side is not in this repository).
3. Order: TeX's: the first pass left to right, then the spacing pass.
4. Invariant: the node tree (boxes with w/h/d/shift, chars, kerns, glue widths, rules) equals what \showbox prints
   for the same source in the same preamble, every dimension in sp (tests/test_texmath.py, recorded from TeX).
5. Edge cases (parser and tree): an empty nucleus under a script (x^2 after nothing); a script on a script (refused);
   a single char in a group (the group is its nucleus, §1186); the italic kern kept in width but dropped from the
   list (§721); rebox of a lone char with and without a kern; a fraction narrower in its numerator and in its
   denominator; display limits, \nolimits; a cramped superscript (denominator); the 4ξ8 clearance in both branches;
   negative mu glue (\!); every symbol of the tables once; an unknown command (refused, not guessed).

## inkdrill/texline.py: a LaTeX text line (with inline maths) set as TeX's horizontal mode sets it (Python)

1. Input: a reading line's LaTeX text (judge.latex_text), UTF-8, with \( \) or $ $ maths; LaTeX's t1enc.def and
   utf8enc.dfu and ecrm1000.tfm from the TeX tree. Largest real value: about 120 characters a line; 2600 open lines.
2. Algorithm: tex.web's main loop, label by label (§1034-1040: lig/kern programs, the right boundary char, ligature
   stack ops 0-11), interword glue with the space factor (§1041-1044, latex.ltx's sfcodes), blanks skipped after
   control words and control spaces (§354); maths through texmath. A word ends at a space, brace, maths or robust
   command; UTF-8 and \chardef characters continue it (probed on TeX). Cost: linear in the characters; each pair
   walks one char's lig/kern program.
3. Order: left to right, as TeX reads.
4. Invariant: the hlist equals TeX's \showbox of \hbox{line} in the same preamble (tests/test_texline.py; on the
   open pages, scratch, 2459 of 2459 distinct lines).
5. Edge cases (parser and state machine): a ligature after a ligature (ffi); the boundary kern at a word end, before
   a space, a brace, a robust command, a period; a non-ASCII capital (sfcode 999); a tie and a control space after
   a period; maths after a period; unbalanced braces, CJK, Cyrillic, unknown commands (refused).

## inkdrill/texpage.py: a reading line's page as the scan judge's group document ships it (Python)

1. Input: one line's LaTeX text at 10 pt, or one display \[ \] alone (varwidth's empty first and last line, interline
   glue §679, \belowdisplayshortskip 6 pt plus 3 minus 3, the formula at its natural width between kerns). Largest real value: a line of about 120 characters;
   486 text-line pages in the five open outside documents.
2. Algorithm: texline's hlist as varwidth's single paragraph line at its natural width (kern 0, indent box,
   \parfillskip, \rightskip; a final glue becomes the penalty, §816), \vcenter on cmsy10's axis (§736), the 2 pt
   border, the page row, the box with \special{papersize}, standalone's head and foot boxes. Cost: one hpack/vpack
   per level over the line's nodes, linear.
3. Order: inside out, as TeX packs.
4. Invariant: the tree equals TeX's \tracingoutput of the same line in judge.compile_lines' document (boxes,
   dimensions in sp, chars, kerns, glue widths, colour whatsits, the special), held by tests/test_texpage.py; scratch,
   490 of 490 open outside pages that texline and latexmath accept (486 text, 4 display).
5. Edge cases (geometry): a line wider than the 345 pt hsize (the outer boxes widen); a line ending in a space; blanks
   before the line; maths first and last; depth beyond the axis offset; one character.
6. Printing (log_text, G4): show_box's walk (§182), an explicit stack; print_scaled (§103), print_ASCII as pdfTeX
   writes a log (§49; bytes above 127 raw), the fonts' page first. Held by: every character printed as TeX printed
   it on the fixture, and the writer giving the same bytes from TeX's listing and ours.

## inkdrill/pdfwrite.py: shipped page boxes to a PDF (Python; clean-room, docs/cleanroom/pdfwrite-brief.md)

1. Input: a box listing as TeX's \tracingoutput prints it, or texpage.log_text. Largest real value: 319 pages,
   8847 characters (one of the brief's five open documents).
2. Algorithm: read the listing into a tree (ITEMS, one reader per item kind); give each character the one font its
   identifier names; lay the lists out (HLIST, VLIST: TeX's ship-out walk, glue set from the box's width); write
   the content streams, fonts (whole Type 1 files, encodings, ToUnicode) and page objects. Conventions and the
   experiments behind them are in docs/cleanroom/pdfwrite-notes.md. Cost: linear in the listing's items; per
   process ~2 s once for the TeX tree (kpsewhich, pdftex.map), then 1.1 to 2.5 ms a page (60 to 480 pages).
3. Order: pages in listing order, each page's items in list order.
4. Invariant: pages render as pdfTeX's (tests/test_pdfwrite.py on the fixture's 15 pages; scratch, 561 of 561 on
   the brief's five documents); TeX's listing and texpage's give the same bytes; colour switches reach the streams.
5. Edge cases: a stretched box with 10fil (printed ratio off by several sp), a shrunk box's sign, every character
   code's printed form, an identifier naming several fonts (refused), leaders (refused), running rule dimensions.
## c/aa/aa.c + inkdrill/aarender.py: polygons to anti-aliased grey by exact coverage (C via ctypes; Python oracle)

1. Input: a page's flattened glyph outlines and rules in pixel coordinates (floats), page size in pixels. Largest real
   value: a letter page at 400 dpi, 3400 x 4400 px, ~3000 glyphs of ~60 segments.
2. Algorithm: signed-area accumulation (as font-rs): each segment adds, to the cells of every pixel row it crosses,
   the signed area between it and the row's right end; one running sum over the buffer turns that into each pixel's
   covered area. Coverage = min(1, |sum|): holes cancel by winding, overlapping glyphs saturate at 1 (their union).
   Cost: segments x rows crossed, plus one pass over the pixels; no per-glyph search.
3. Order: segments in any order (addition commutes up to float rounding); one prefix sum in raster order.
4. Invariant: the coverage of a page sums to the polygons' area (non-overlapping), a pixel-aligned square gives
   exactly 1 inside and 0 outside; C equals the Python loop to 1e-5 per pixel.
5. Edge cases: horizontal segments (no area), segments within one pixel column, segments crossing many columns,
   points on the canvas border, a hole, two overlapping squares (union, not 2).

## inkdrill/synth.py: synthetic scan pages with exact per-glyph truth (Python; synth1, fields agreed with eqlists)

1. Input: a seed and a page count; content from synthtext's own word lists and a formula grammar over what latexmath
   sets (no library page, no evaluated text). Largest real value: a letter page at 10 pt, ~45 lines, ~2500 glyphs.
2. Algorithm: each line set by texline/latexmath (displays by latexmath in D style, centred in \textwidth), stacked
   with interline glue (§679) and display skips; one walk over the page's box tree (hlist_out/vlist_out, §619-629)
   gives every char and rule its position, and each char's provenance (latexmath's Leaf: the token and font command)
   ties it to its formula and mexpr leaf. The image is drawn from the same Type 1 outlines (type1 -> charstring ->
   scan.flatten -> aarender), so truth and ink cannot disagree; then one noise model. Cost: linear in glyphs
   (outline flattening per distinct glyph, cached) plus the pixels.
3. Order: lines top to bottom; glyphs in hlist order, which is reading order within a line except scripts and
   limits, whose order mexpr records.
4. Invariant: every clean-ink pixel lies in its owner's ink box; coverage sums to the outlines' area minus overlaps;
   each formula's mexpr leaves cover exactly its glyphs and rules; the same seed gives the same bytes.
5. Edge cases: a line is the largest token prefix that fits \textwidth (binary search) and is justified (§1044 glue)
   except a paragraph's last; an item that does not fit the page ends it and leaves no formula behind; a display
   wider than \textwidth is dropped; overlapping ink (owner: the larger coverage, ties to the lower index; counts
   kept); a glyph with no pixel at half coverage (a 0.4 pt bar at 100 dpi: ink_px_count 0); fractions (the bar is
   a rule leaf and a relation endpoint); operator names (\sin: one leaf, three glyphs); primes; equation numbers.
6. Display blocks (eqlists, 2026-12-27: the cases display detectors miss): 'aligned' (cells right | left at the
   relation, amsmath's {} before the right cell, \jot between rows, the number on the last row) and 'multline'
   (first row flush left by \multlinegap, the continuation flush right a quad before the number). One formula per
   block, lines = its rows, mexpr GRID (cell, rowend; an empty left cell keeps its column), relations right within
   a row and below from each row's first non-empty cell; a block is placed whole or ends the page.

## c/aa/aa.c aa_jpeg + aarender.jpeg_py: a JPEG's quantisation loss on a grey page (C; Python oracle)

1. Input: a grey page, w x h bytes, and a JPEG quality 1-100. Largest real value: A4 at 175 dpi, 1447 x 2048, q92
   (every ibm50 page: 48 of 50 4:4:4 grey, all q92, `identify %Q`).
2. Algorithm: per 8 x 8 block (edge blocks padded by repeating the last row and column), level shift -128, the 2-D
   DCT-II (separable, float), division by the IJG luminance table scaled to the quality (q < 50: 5000/q, else
   200 - 2q, percent, clamped to 1..255) and rounding, multiplication back, the inverse DCT, +128, rounding and
   clamping. No entropy coding: it is lossless, so the pixels equal a baseline JPEG's up to the decoder's IDCT
   rounding. Cost: 2 x 8 x 8 x 8 x 2 multiplications per block, linear in pixels.
3. Order: blocks in raster order; each block independent.
4. Invariant: quality 100 changes no pixel by more than 1 (table all 1s); a flat block is returned unchanged; C
   equals the Python loop byte for byte on small pages.
5. Edge cases: w or h not a multiple of 8 (padding, the padded pixels dropped), values clamped at 0 and 255.

The noise model `ibm1` (fitted to ibm50 page statistics, work/run-files/synth/exp/pagestats.py, medians over the 50
pages; no reading and no display of ibm50 used): A4 at 175 dpi, paper 255, ink 0, grain sd 1.0, blur sigma 0.40, then
aa_jpeg at q92. Measured (6 pages per setting, work/run-files/synth/exp/fit.py): ink 15.5 / noise 1.17 / edge 1.13 /
stroke 1.85 px / specks 177 per Mpx, against ibm50's 16.5 / 1.2 / 1.13 / 2.02 / 159. Stroke stays 8 % thin, below
ibm50's 1.87-2.38: CM is lighter than the Times of many ibm50 papers; sigma 0.5 reaches 2.07 but ink 37.5 and edge
1.20 leave the range, so stroke waits for version 2's Times pages.

## inkdrill/synth.py geometry and two columns (synth1 version 2, first half)

1. Input: paper (letter, a4) and columns (1, 2). Geometry is LaTeX's own, in sp, recorded from pdflatex
   (article 10pt, one-sided; \typeout{\number\textwidth} etc.; work/run-files/synth/exp/geom): text width and
   height, \oddsidemargin, \topmargin, \columnwidth, \columnsep 10pt, \topskip 10pt, \headheight 12pt, \headsep 25pt,
   1in = 4736286 sp. The text's left edge is 1in + \oddsidemargin, its top 1in + \topmargin + \headheight + \headsep.
2. Algorithm: each column is filled in turn to \textheight: a column's first box sits max(\topskip - height, 0)
   below the top and its glue above vanishes (discardable items at the top of a page); a group (a line, a display, a
   whole block) goes on while page total + gap + height + max(0, depth - \maxdepth) <= \textheight (§1002-1008,
   \maxdepth = 5pt); a group that does not fit starts the next column, or ends the page after the last. Lines are set
   to \columnwidth and displays centred in it. Cost: unchanged, linear in glyphs.
3. Order: column 1 top to bottom, then column 2: reading order; formulas are numbered in it.
4. Invariant: every ink box of a column lies inside it (no glyph crosses the gutter); the geometry numbers equal
   LaTeX's; lines[i].column and page.columns record it.
5. Edge cases: a display at a column's top (no \abovedisplayskip), a block that does not fit (moves whole), the last
   line's depth beyond \maxdepth, a paragraph split across the column break (its lines continue at the next top).

## texmath.Setter.var_delimiter / left_right: a delimiter grown to a size (tex.web §706-714, §762)

1. Input: a delimiter (small family and char, large family and char), the style and the size it must cover; for
   \left ... \right, the inner list's height and depth. Largest real value: a cases brace over three rows, ~40 pt.
2. Algorithm: §707: try the small char at the current size, then at the larger sizes up to text size, following each char's
   successor chain (list tag) and keeping the tallest seen, stopping at the first that reaches the size or at an
   extensible char; then the large char the same way. §713: an extensible char is built as a vbox: bottom, then
   repeaters, middle, repeaters, top, each a char box; n repeaters so the total reaches the size (twice n with a
   middle). The box is centred on the axis. §762: size = max((d1 div 500) * \delimiterfactor, 2 d1 -
   \delimitershortfall), d1 = max(inner depth + axis, inner height + depth - that), 901 and 5pt as in LaTeX.
   Cost: the successor chain (a few chars) plus the repeaters, linear in the size.
3. Order: as §707 and §713 list them; the vbox's list top first.
4. Invariant: equal to TeX's box for the same request (\showbox fixture); a null delimiter is an empty box of
   \nulldelimiterspace.
5. Edge cases: a size the small char already covers, the largest successor not enough (the extensible recipe), a
   recipe with a middle (the brace), a request in script size.

synth's cases display (amsmath): lhs = \left\{ array \right. with the array @{}l@{\quad}l@{}, cells in text
style, rows on \@arstrut (\arraystretch 1.2: 10.08 pt / 4.32 pt), \lineskip and \baselineskip 0, vcentred (§736).
Display mixes (--mix): prose is version 1's draw (its pages byte-identical); blocks puts a display in every paragraph,
numbers 80 % of them, and draws single 10 %, aligned 35 %, multline 20 %, cases 35 %, for the readers' block work.

## texmath.Setter.make_accent: a char accent over a nucleus (tex.web §738-742)

(Written after the code, the same day; the TeX fixture held it from its first run.)
1. Input: an ord noad with an accent ('char', fam, code) and its nucleus; LaTeX's \skewchar (cmmi '177, cmsy '60).
2. Algorithm: skew s = the nucleus char's kern with its font's skewchar (0 for an mlist or a font without one); x =
   the nucleus cramped; the accent's successors while no wider than x; delta = min(height x, x-height of the
   accent font); scripts on a char nucleus move inside it first (delta grows by the new height); the accent char
   in a box of width 0 shifted s + (w(x) - w(accent))/2, a kern -delta, x: a vbox as wide as x, at least x's height.
   Constant work per accent.
3. Order: as §738 lists it. The noad spaces as an ord (§761) and is not ord..punct for make_ord's lookahead (§752),
   and a group holding it is not collapsed into a nucleus (§1186: only an ord noad is).
4. Invariant: equal to TeX's \showbox (tests/fixtures/texmath-showbox.txt, seven accent sources).
5. Edge cases: an mlist nucleus, a digit (cmr: no skewchar), scripts on the accented char, an accent at script size.

synth: mexpr ACCENT {base, accent}, relation base -> accent "above". --mix glyphs (coordinator 2026-12-27, for
glyphdrill3's G layer): inline formulas at 0.25 of words and one-row displays from synthtext.confusable, the pairs
1/i/l, tilde/bar, >=/2 and upright/italic d e i p in context. The column guard skips accent glyphs: their advance
is set in a box of width 0 and overhangs (a \hat over v, 0.5 px); their base is checked.

## inkdrill/vf.py: a virtual font's packets, for Times pages (synth version 2b; rule-6 note synth/notes)

1. Input: a .vf file (ptmr8t.vf: one base font ptmr8r at 10 pt, 256 short packets; mathptmx's later), the size it
   is loaded at. Largest real value: 256 packets of a few bytes each.
2. Algorithm: read pre, the font definitions (fnt_def1-4: number, checksum, scaled size, design size, area, name),
   then the packets (short: length, code, tfm width; long: 242) up to post. A base font's size is its definition's
   scaled size s, a fix_word of the VF's size (vftovp's FONTAT R s/2^20). Each packet is run as DVI with its own
   h, v, w, x, y, z and stack, in units of the VF's design size scaled to the loaded size (§571's store_scaled, as
   the TFM loader does): set_char/set1 and put, set_rule/put_rule, right, w, x, down, y, z, push, pop, fnt_num/fnt.
   -> per code: [(base font, code, dx, dy)] and [(dx, dy, w, h)] rules. Linear in the packet bytes, read once.
3. Order: packets as written; one result per code, cached per (file, size).
4. Invariant: a packet's moves and set widths sum to the VF char's TFM width within 10 sp (ptmr8t at 10 pt: 211 of
   217 one-line packets exact; the six others are composites like SS, where vptovf rounded the summed width).
   TeX lays out by the TFM width, the driver draws by the packet; synth does the same.
5. Edge cases: a packet with a kern (the ff ligatures: f, w2 -0.25 pt, f), a code with no packet (absent from the
   TFM too), a ptmr8r code reached through 8r.enc to a NimbusRomNo9L glyph name, a rule packet.

## synth --text mathptmx: Times maths (mathptmx's four virtual families)

1. Input: mathptmx.sty's symbol fonts: operators zptmcm7t, letters zptmcm7m (\skewchar 127), symbols zptmcm7y
   (\skewchar 48), largesymbols zptmcm7v, one file at every size (<-> in the .fd), each a virtual font over ptmr8r,
   ptmri8r, psyr, psyro, cmmi10, cmsy10, cmex10, rsfs10 at FONTAT 0.9, 1.0 or 1.44.
2. Algorithm: latexmath.fonts("mathptmx") names these four at 10, 7 and 5 pt; texmath sets with their TFMs as it does
   CM's (§700-767 unchanged); synth draws each char through vf.py to its base glyphs. A base font's pdftex.map effect
   is applied to its outline: SlantFont s maps (x, y) to (x + s y, y), ExtendFont e to (e x, y) (psyro: .167 slant).
   Cost per glyph as before, plus one packet run per (font, size, code), cached.
3. Order: unchanged; the packet's chars in packet order.
4. Invariant: equal to TeX's \showbox under \usepackage{mathptmx} for texmath's own fixture sources (a fixture recorded
   with that preamble); CM pages byte-identical.
5. Edge cases: a packet in a FONTAT 1.44 font (big delimiters), a slanted Symbol glyph (psyro), an accent's skew from
   zptmcm7m's skewchar, a char a family lacks (Unsupported, as in CM).

## inkdrill/scanjudge.py ring_holes: a ring the cut at 128 broke keeps its hole (Python; sections 2-3 hold)

1. Input: the page's grey (300 dpi), its components A at cut 128 with holes, the text-like indices; T text-like
   components, b their box area (a letter: ~20 x 20 px).
2. Algorithm: for each text-like component, crop its box plus one pixel from the grey, cut the crop at RING_CUT
   (lighter: ink grows monotonically, so A lies in one component of the lighter cut), label the crop (ink_components)
   and take the component whose box holds A's. If its box stays inside the one-pixel margin, it joined no
   neighbour: holes = max(holes at 128, its holes). Otherwise A's holes stand. Cost O(T * b), no N x N.
3. Order: per component, independent; A's own boxes are not changed, only the hole field.
4. Invariant: holes never fall; a component whose lighter cut reaches past its margin is untouched; a filled counter
   (no hole at the lighter cut either) stays a HOLES finding (lib:025faeafae2f, the docstring's rule).
5. Edge cases (state): a component at the page edge (crop clipped); a lighter cut that splits nothing and adds
   nothing (holes equal); two A components in one lighter component (refused by the margin test, or equal holes).

## inkdrill/texline.py faces, latexmath.py alphabets, texmath.py §753: synth --faces (Python; sections 2-3 hold)

1. Input: a line's source with \textbf{..} \textit{..} \emph{..} (one level or nested) and formulas with
   \mathbf{..} \mathit{..}; N its tokens.
2. Algorithm: tokens() emits a face token for each font group and an end token for its brace; hlist keeps a stack of
   (bold, italic), switches the font (FACES: EC or Times T1 faces), flushes the word (a font change ends the
   ligature/kern run), and after each switch runs LaTeX's \maybe@ic: in the font now current, if it is upright
   (TFM slant <= 0) and the next token is not in \nocorrlist (, .), \sw@slant (unskip, \/, reskip). Maths: \mathbf
   and \mathit are \mathrm's group in families 4 and 5 (cmbx/cmti, ptmb7t/ptmri7t); make_ord forms §753's
   ligatures (=:, =:|, |=:, |=:|, the > variants), relinking the noads and restarting as tex.web does. O(N).
3. Order: tokens in source order; a group's end restores the state saved at its start.
4. Invariant: TeX's \showbox equals ours on every faces fixture case (33: CM, Times, mathptmx); without --faces no
   draw changes, so every earlier page is byte-identical.
5. Edge cases (state): a face at the line's start (no tail: no correction); a group ending before , or .; nested
   \emph (toggles the shape); a maths ligature that absorbs a char (its glyph keeps the first char's source; the
   absorbed char has none); cmti at 5 pt from cmti7.

## inkdrill/fonttable.py: one reference page per font, degraded as synth's pages (Python; sections 2-3 hold)

1. Input: a font (TFM name and size), a noise model (synth.MODELS), a dpi; N = the glyphs set: the codes 33-126
   the font has, and its fi, fl, ff ligatures found in its own lig/kern program (f followed by i, l, f), each
   repeated R = 12 times.
2. Algorithm: each repeat of each glyph goes in a cell of a fixed grid inside 40 pt margins (cell = 1.6 quads wide,
   1.9 sizes tall), its origin moved by a sub-pixel phase (repeat r: r * golden ratio mod 1 px, in x
   and y) so the repeats sample the pixel grid; synth.Outlines gives the polygons, aarender the coverage, synth's
   owners the owner map, aarender.scan the clean and the noisy page. O(N R) glyphs, each drawn once.
3. Order: glyphs in code order, ligatures last; repeats row by row.
4. Invariant: every ink pixel of the clean page is owned (ink_unowned 0), no two cells' ink boxes overlap
   (shared_px_count 0 on every glyph), every glyph's ink box lies inside its cell.
5. Edge cases (state): a code the font lacks (skipped and listed in the truth); a font with no fi/fl/ff ligature
   (listed as missing: cmmi, Courier); a virtual font (drawn through its packet, as synth does); cmr7/cmmi7 at 7 pt.

## inkdrill/unitscore.py: layer B, a reader's symbol units against synth's owner map (Python; sections 2-3 hold)

1. Input: a synth page (truth.json, owner.pgm) and a reading of it with units (pdfreader/gd3 --units: per maths
   line its region and units, each a box_pt); G the page's maths glyphs and bars, U the units, P the pixels.
2. Algorithm: a glyph is REACHED when its ink box centre lies in the region of a line that carries units, else NOT
   REACHED (layer L's loss, in the same row; never dropped from the count), or UNREPORTED where the line's text holds
   maths but the reader wrote no units for it (an output gap of --units). Each unit box (box_pt * dpi / 72 on the
   media box) counts the owned ink pixels inside it per element: share = pixels of g in u / g's owned pixels. With T
   (default 0.25): a reached glyph is LOST (no unit holds >= T of it), BROKEN (two or more do) or held by one; a
   unit is NOISE (no glyph >= T) or MERGED (two or more independent glyphs: an accent held with its base, the
   truth's ACCENT node, folds into it and counts as ACCENT_JOINED; held apart from it, ACCENT_SPLIT); a glyph is
   merged when its unit is. O(G + sum of unit box
   areas): one pass over each box's pixels.
3. Order: units in reading order; glyphs by truth index; classes from TeX's math codes (latexmath.mathchar).
4. Invariant: per row, reached + not reached = maths glyphs; lost + broken + held = reached; every unit is noise,
   merged or single.
5. Edge cases (state): a glyph with no owned pixel (counted apart, "no ink"); a unit off the page; a page with no
   reading (every glyph not reached, row marked); units overlapping (a pixel counts in each box).

## inkdrill/unitscore.py --layer G: a unit's label against its glyph's (Python; sections 2-3 hold)

1. Input: as layer B, plus each unit's top label (pdfreader: cand[0][0]; gd3 symbols: c); G the glyphs a unit
   holds ALONE (one unit holds it and that unit holds no other independent glyph): the only glyphs whose label
   a reader can be held to; broken, merged and lost glyphs stay layer B's.
2. Algorithm: the glyph's key is its token normalised (ALIAS: \leq -> \le, \ast -> *, ...; \mathrm{x} -> x; a
   function name's glyph by its own printed letter, the truth's label); the unit's label normalised the same way.
   RIGHT if equal, CASE if equal ignoring case (o/O, c/C, s/S, ... at scan resolution), else WRONG; a confusion
   table counts (key, label) pairs. O(G) after layer B's pass.
3. Order: as layer B; confusions sorted by count, then key.
4. Invariant: per row, right + case + wrong = alone (the glyphs scored), and alone <= held.
5. Edge cases (state): an accent folded into its base (scored with its base's unit? no: the unit's label is the
   base's; the accent is not scored, counted as joined); a unit with no label (counted wrong, label "");
   \prime, big operators, delimiters by their token.

## inkdrill/rtscore.py: layer R/T, a reader's display LaTeX against the truth's relations (Python; 2-3 hold)

1. Input: a synth page and a reading (pdfreader lines.json / gd3 --hypotheses); per reader display line its LaTeX
   and its units or symbols; E the truth's relations of the display formulas, n leaves per display row.
2. Algorithm: the owner pixels under the line's units pick the truth formula and its printed rows (>= 10% of the
   ink). The reader's LaTeX, rows split on \\ with environments, & , \tag and size commands removed, goes through
   latexmath and synth's own mexpr builder and relations (the code that made the truth's). Leaves of both trees, in
   canonical order (base sub sup; bar num den; base accent), are aligned by edit distance on normalised labels
   (unitscore.norm_label): O(n m) per row, n, m <= one display row's leaves (tens), never page-wide. Each truth
   edge within a row is RIGHT (the aligned ends carry the same kind), WRONG_KIND, MISSING, or UNALIGNED (an end
   not aligned: B/G/L); a reader edge between aligned ends with no truth edge is EXTRA. Kinds: right, sub, sup,
   limit_above, limit_below, frac_num, frac_den, accent. A display the reader wrote that does not parse keeps its
   rows' edges as MISSING_UNPARSED; display rows no reader line covers are NOT_REACHED.
3. Order: reader lines in reading order; edges by truth index.
4. Invariant: per row, truth edges = right + wrong_kind + missing + missing_unparsed + unaligned + not_reached;
   truth against itself scores every within-row edge right.
5. Edge cases (state): an edge across printed rows (a grid's below, a multline join) is layer L's, counted apart
   (cross_row) and not scored; a multi-glyph leaf (\sin) by its first glyph, as synth's relations are; a fraction
   bar is a leaf "-" in both trees.
   The row carries reached (truth - not_reached - cross_row) and right_kind as a share of reached and of truth.
   --scope inline: a text line's k-th \( \) run (k from 1, as gd3 writes it) is one reader item, its boxes the symbols with "run" k (gd3
   24749bf), scored against the inline formulas the same way; all: both. Default display.
   Fragments: every reader item that reads one formula is scored with the others (gd3 splits an inline formula
   into several runs), less an item whose glyphs are within another's; each fragment aligns only with the truth
   leaves under its own units, a leaf owning no pixel joining its tree-order neighbour's fragment; an unparsed
   fragment takes the edges at its own ink. Gate: inked_aligned / inked (the alignment's rate on what the
   reader's units hold), apart from leaves / aligned, which also counts what a reader left out of its runs.

## inkdrill/lscore.py: layer L, the extent of each maths formula in a reader's text (Python; 2-3 hold)

1. Input: a synth page (truth glyphs with mode, formula, line; formulas display/inline) and a reading's lines
   (region, type, text with \( \) runs; a math record is one maths span). No units are read.
2. Algorithm: each truth glyph goes to the reader line whose region holds its ink centre (lines sorted by top, a
   scan per glyph that stops at the first line below it). Per reader line, its token stream (text characters
   outside runs; a run's LaTeX leaves via rtscore.reader_tree, fraction bars dropped, \sin as letters; a math
   record's leaves, its \tag as text) is aligned by edit distance with the line's truth keys (a text glyph's
   label letters, a maths glyph's unitscore.glyph_key): O(n m) per line, never page-wide. A glyph is IN_MATH (with
   the span id) if aligned to a maths token, IN_TEXT if to a text token, else UNALIGNED; NOT_REACHED with no line.
3. Per formula: exact (every glyph in maths, one span per printed row, its spans hold no other formula's or text
   glyph), split (two or more spans within one printed row), merged (a span of it holds another formula's or a text
   glyph). Order: pages sorted, formulas by index.
4. Invariant: glyphs = in_math + in_text + unaligned + not_reached per row; exact formulas are neither split nor
   merged; the truth's own text scored against itself is all exact, recall and precision 100.
5. Edge cases (state): a ligature glyph (fi) is its letters, in maths if any is; an unparsed run falls back to its
   symbol tokens (counted unparsed_spans); Unicode Greek and operators in text map to their commands, so a maths
   glyph a reader wrote as text still aligns (and counts in_text).

## tools/synthdisplays.py: synth sets of matrix and stacked displays, for a reader's display-box join (Python)

1. Input: a kind (matrix | stacked), a page count, a first seed; output OUTDIR/pNNNN/{truth,scan,clean,owner} as
   synth set4 (model ibm1, 175 dpi). Text lines are synth's (_line); displays come from synthfixture's items.
2. Algorithm: matrix: pmatrix / bmatrix, 2-5 rows of 2-4 cells (amsmath's array: text style, columns centred
   2\arraycolsep apart, rows on \@arstrut touching, vcentred on the axis), \left \right grown to it (§762), led
   by a formula 40 %, with ", \quad rest" 30 %; stacked: two numbered one-row displays with no line between, the
   second led by a big operator with limits or \biggl( \biggr) (amsmath: 2 x 1.2 \ht\strutbox), the skip
   between them drawn from {10, 7, 4, 2, 0} pt; one in four groups is a control, a 2-row aligned display
   numbered once.
3. Order: per page, paragraphs of 2-4 lines, then a display group, until the column is full.
4. Invariant: every page passes synth.build's always-on checks (ink owned, nothing outside the column, no empty
   line); truth: a matrix is ROW[lhs, SYM ( \left, GRID, SYM ) \right, rest]; each stacked display its own formula.
5. Edge cases (state): a group wider than the column is drawn again (up to 6 times, then left out); the skip
   is the total glue between the two (\belowdisplayskip of the first included), never below TeX's \lineskip.

## tools/faceset.py

1. Purpose: a synth set in four other maths faces (newtx, libertinust1math, Euler, Fourier), display-heavy, with
   exact truth, born PDFs and ibm1 scans, so a reader's height rules (gd3's limit-strip cut at 1.2 line heights,
   measured by c7 on CM only) can be checked per face (coordinator 2026-12-29).
2. Algorithm: synthtext's prose and this file's displays (big operators with limits, \left \right, \big..\Bigg,
   plain delimiters) are set by pdflatex in the face's own packages; TeX's shipped box (\tracingoutput) is read
   by pdfwrite's reader and laid out at pdfTeX's 1in origin; each glyph's ink is
   its own Type 1 outline through vf.py; scan and owner as synth's.
3. Order: per page, 9 paragraph + display pairs (more than a page holds); only the first page is kept.
4. Invariant: every source operator and delimiter of a kept display is found as a glyph (an extensible stack
   counts one), all ink owned, and each glyph's ink box in Ghostscript's 700 dpi render of the born PDF matches
   its outline box (per line median <= 0.75 page px, an operator or delimiter <= 1.0).
5. Edge cases (state): inline maths is not marked (its glyphs are text glyphs); a tag's glyphs are role number,
   outside the formula; the histogram's denominator is the median line box over lines with no display (c7's).

## tools/groupset.py

1. Purpose: groupset1, a small synth set of display groups for a reader's display join (pdfreader's sd_proseless
   over-merge, coordinator 2026-12-29), so the join is tested without the reserved books: what is one display,
   which displays share a relation column, and where prose separates them.
2. Algorithm: four page kinds of invented content, set by pdflatex in Computer Modern: (a) displays with no prose,
   lap-centred `=` (\\mathllap, \\mathrlap) against plain ones; (b) catalogues of name and number rows without rules,
   two or three columns (\\halign in vertical mode, one row a line); (c) continued and mixed align groups in prose;
   (d) German derivations, a short prose row between steps. Truth is faceset's: TeX's shipped box, outlines, ibm1.
3. Order: each row's first cell carries a \\special naming its group and row, so the truth's rows come from the
   box, not from the source; only the first page is kept, and a group is refused if it has a row on a later page.
4. Invariant: every row of a kept group is found as one line with its own marker; each maths group's source
   operators and delimiters are found as glyphs (faceset's count guard); faceset's ink and Ghostscript checks hold.
5. Edge cases (state): whether two groups' relation signs line up is measured (the x of each first relation glyph,
   within 1 px), never taken from the source; a group's kind is single, aligned, continued, mixed, list or table.

## tools/facescore.py

1. Purpose: one committed scoring command for faceset1 (coordinator 2026-12-29, for the pdfreader release report):
   a reader binary in; per route (scan, born) and face, the display edit total, exact displays, missed displays
   and false displays against the TeX-box truth out. It replaces d0's and c7's scratch scorers with c7's measure.
2. Algorithm: each page is read by the binary in a folder of its own, from born.pdf (born) or from scan.pgm
   wrapped as an image-only 175 dpi PDF (scan); a truth display collects the reader's maths lines whose region
   centre lies in its box widened by 5 truth px (2.06 pt), top first; the score is the character edit distance
   between both after c7's normalisation (no spaces, &, \\, \tag, \[ \], aligned wrapper).
3. Order: pages in face and name order; one reader process at a time; truth page 1 against reading page 1.
4. Invariant: every truth display gets exactly one row (a display with nothing read scores its full length, and
   counts as missed); a reader maths line whose centre lies in no widened truth box counts as one false display.
5. Edge cases (state): a reader that writes no lines.json and no JSON on stdout scores every display missed and
   is counted in the failed-page column; reading regions are scaled by rtscore.region_dpi (units_frame, then
   px_per_pt, then 400); born.pdf may hold two pages, and only page 1 is scored.
