"""scanjudge.py -- the judge's scan route: a reading compared with a page that has no glyph layer (`inkcmp-judge
... --route scan`).

Why: a scan, or a scan under an invisible OCR layer, has no glyphs to pair a reading's characters with, so the glyph
route cannot judge it, and 9 of the 30 board pages had no residual in any column (board37). MathPix and Gemma4 read
those pages' pixels; this route puts them on the board.

How (the rule-6 experiment, work/run-files/scan-exp, gate passed 2026-11-21: a reading with 5% of its words dropped,
or 5% of all its characters substituted, scored worse on 10 of 10 born-digital pages; Spearman 0.867 against the
glyph route's residual on the same pages):
- A: the page rendered at 300 dpi grey, cut at 128, its ink components (nest) with their holes. The page's text layer
  is never read.
- B: the reading's lines set by the judge's own compile_group at 10 pt in Computer Modern, face commands dropped --
  a scan tells no font -- one snippet page per line, rendered at SNIP_DPI (600) and cut alike.
- Each line's rendered components are mapped onto the page's ink inside the line's box by extent (x and y scaled
  separately): word by word where the line has as many rendered words as page words, the whole line otherwise (changed
  2026-11-28: the scan floor, board 114: a reading equal to the reference, MathPix, scored 0.31-0.40 from the setting
  alone; 0.11-0.18 now). Then counted by component: MISSING, text-like page ink no rendered component covers (outside the boxes
  too: a line the reading left out is missing ink); INVENTED, a rendered component with no page ink under it; HOLES, a
  rendered component over exactly one page component whose hole count differs.
- SWAP: a component the reading set as t or n whose rival's CM template fits better (`swaps`; off where the face
  fits CM for neither letter).
- residual = (missing + invented + holes + swaps) / text-like page components (height 0.3-2.5 of the median component's,
  width at most 5 of it: figure ink is left out), less the small ink of a picture, told by its texture from the page's
  own grey (`pictures`; `picture` in SCAN1), never from a reading's image regions.
- The cap: a line's missing, holes and swaps cost at most the page ink it owns (`capped`); its invented ink over paper
  or over picture ink costs in full (`invented_paper`, coordinator 2026-12-25).

Guarantees:
- G1 The page's text layer is never read: neither `judge.chars` nor `judge.trace` is called on the page. The
  reading's own snippet is read (`char_boxes`), to name the character each rendered component belongs to.
- G2 A snippet document that does not come out sets no line: every page component is then missing (as the glyph
  route, where a failed document fails every line).
- G3 The output names the blind class on every page: a substitution with the same topology (t/n, n/u, l/1) is not
  seen, and a scan residual is not comparable with a glyph-route residual (they are never averaged).

Measured limits, left as they are (2026-11-30, the 7 board scan pages x MathPix/ours, 260 plants per kind, one per
line, in words of 3+ letters; work/run-files/scan-invented and scan-delete):
- A DELETED letter is seen 41-45 %: the shorter rendering is stretched over the page word and every page centre lands
  under a rendered box, so only a hole count that differs shows it (insertions 85 %, substitutions 87 %). Counting a
  word off its line's x scale by more than 0.6 of a letter saw 88 % of them, but 45 of 60 such words on the
  unplanted readings were the reading's right text (maths, fractions, ligatures, a historic face) against 4 errors;
  keeping only text words with one page component more than the rendering, which the other column fits, kept 1 of
  those 60 and saw 57 %. Parked (coordinator): on scans a deletion is a text-side measure.
- A RING THE CUT BROKE is not a filled counter: a page component's holes are its holes at 128 or at RING_CUT (170),
  whichever is more, where the lighter cut joins it to nothing (`ring_holes`; set6 p1-20, synth Times at 175 dpi:
  holes precision 40.2 -> 79.4 %, correct lines flagged 94.4 -> 40.1 %, planted swaps seen 35.0 -> 53.6 %).
- A COUNTER THE SCAN FILLED (page holes < the setting's) stays a HOLES finding: at classify's 12 x 12 a page c and
  an e with its eye filled are one blob, so excusing it against CM's outline, against the page's own letters as the
  judged reading labels them, or as the other readings label them, also excused a reading that set every c as e
  (lib:025faeafae2f p153, BH1-9add65ca p113: its cost fell to 0 or below).
"""
from __future__ import annotations

import bisect
import collections
import functools
import glob
import json
import math
import os
import re
import shutil
import sys

from . import cellshape, nest, pnmio, raster
from . import tool

DPI = 300
#: the reading's snippet is rendered at twice the page's resolution: at 300 dpi the grey cut at 128 closes the small
#: eyes of 10 pt CM (e, a), so a correct e over the scan's open one was a HOLES finding (board 114 US6100897A p18:
#: 423 of MathPix's 624 holes were page 1 / rendered 0, nearly all e). The map onto the page scales extents anyway;
#: 600 and 900 dpi measure alike (0.1147 / 0.1126 on US61)
SNIP_DPI = 600
#: word gap: components further apart than this share of the line's median component height start a new word
WORD_GAP = 0.35
BLIND = ("BLIND a substitution with the same topology other than t/n (l/1/I, n/u, c/e) is not seen; t/n is seen "
         "where the face fits CM (swap); a scan residual is not comparable with a glyph-route residual")


_CLIBS = {}


def _clib(name: str, fn: str, restype, argtypes: list):
    """build/<name> (c/, built by make) through ctypes: (ctypes, its function `fn`), or None where it is not built"""
    if (name, fn) not in _CLIBS:                    # by library AND function: one library may offer several
        import ctypes
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "build", name)
        try:
            f = getattr(ctypes.CDLL(path), fn)
            f.restype, f.argtypes = restype(ctypes), [t(ctypes) for t in argtypes]
            _CLIBS[name, fn] = (ctypes, f)
        except OSError:
            _CLIBS[name, fn] = None
    return _CLIBS[name, fn]


def ink_components(mask) -> list:
    """nest.ink_only's regions of a mask with their holes, [(x0, y0, x1, y1 inclusive, area, holes)] in its id order:
    by build/liblabel.so (c/label/label.c, the same run sweep in C; the tests hold the two equal) where it is built,
    else by nest itself. The sweep was a fifth of a scan page in Python (ibm50, 12 pages: 0.89 of 4.3 s)"""
    got = _clib("liblabel.so", "label_components", lambda c: c.c_long,
                [lambda c: c.c_char_p, lambda c: c.c_int, lambda c: c.c_int, lambda c: c.POINTER(c.c_int), lambda c: c.c_long])
    data = mask.data if isinstance(mask.data, bytes) else bytes(mask.data)
    if got is not None and mask.width and mask.height:
        ctypes, f = got
        cap = 1 << 16
        while True:
            out = (ctypes.c_int * (6 * cap))()
            n = f(data, mask.width, mask.height, out, cap)
            if n != -2 or cap >= 1 << 26:
                break
            cap *= 4
        if n >= 0:
            return [tuple(out[6 * t: 6 * t + 6]) for t in range(n)]
    ink = nest.ink_only(mask)
    return [(r.x0, r.y0, r.x1, r.y1, r.area, holes) for r, holes in ink.pairs()]


def components(pgm: str, dpi: int = DPI) -> list:
    """a rendered page's ink components: (x0, y0, x1, y1, holes), half-open, at least 4 px at 300 dpi"""
    # the ink half of nest() only: a hole COUNT is the component's cycle rank, and the background sweep that places
    # the holes cost a third of a scan page (board 191, 7 scan pages: components 4.3-12.6 s of 12-51 s)
    least = 4 * (dpi / 300) ** 2                  # 4 px at 300 dpi, whatever the resolution
    return [(x0, y0, x1 + 1, y1 + 1, holes) for x0, y0, x1, y1, area, holes in ink_components(pnmio.load_mask(pgm, dpi=dpi))
            if area >= least]


def render(pdf: str, prefix: str, first: int | None = None, dpi: int = DPI) -> list:
    args = ["pdftoppm", "-gray", "-r", str(dpi)] + (["-f", str(first), "-l", str(first)] if first else [])
    tool.run(args + [pdf, prefix], check=True, capture_output=True)
    return sorted(glob.glob(prefix + "-*.pgm"), key=lambda p: int(re.search(r"-(\d+)\.pgm$", p)[1]))


FACE = re.compile(r"\\text(?:it|bf|sl|sc|sf|tt)\{")


#: a bar a reader typed in TEXT as the scan draws it: a stroke of CM's \\vert (0.4 pt, 1 em from its depth to its
#: height) with almost no side bearing. CM's text '|' stands in 0.278 em of white, so a reader's "||X||" came apart
#: into one-bar "words" 20 px apart at SNIP_DPI, more than the word gap, where the scan's double bar has its strokes
#: 5 px apart at DPI: every bar was an invented word, and a reading with 'l' for '|' scored better (alex1 p21,
#: glyphdrill3-66: 0.0883 with '|', 0.0789 with 'l'). The braces end the \\kern's dimension, so a space after the bar
#: stays a space. A bar in MATHS keeps the maths font's glyph: \\| is the printed double bar itself, and replacing it
#: cost Gemma4's correct \\(\\|X'_{ij}\\|\\) on the same page (0.1167 -> 0.1174).
BAR = "{\\kern.02em\\rule[-.25em]{.4pt}{1em}\\kern.02em}"


def bars(t: str) -> str:
    """t with each '|' typed in text mode set as BAR; maths ($...$, \\(...\\), \\[...\\], $$...$$) left as it is"""
    out, i, math = [], 0, False
    while i < len(t):
        ch = t[i]
        if ch == "\\" and i + 1 < len(t):
            nx = t[i + 1]
            if nx in "([":
                math = True
            elif nx in ")]":
                math = False
            k = i + 2
            while nx.isalpha() and k < len(t) and t[k].isalpha():   # a control word whole: \\left| is a delimiter
                k += 1
            out.append(t[i:k])
            i = k
            continue
        if ch == "$":
            math = not math
            if t[i:i + 2] == "$$":
                out.append("$$")
                i += 2
                continue
        out.append(BAR if ch == "|" and not math else ch)
        i += 1
    return "".join(out)


def unface(t: str) -> str:
    """a line's LaTeX with its face commands dropped and their content kept: a scan tells no font, and the snippet's
    CM italic over a scan's own italic is another topology than its roman (board 114 lib:fe56cd934435 p56: Gemma4's
    correct \\textit caption, 43 holes findings where MathPix's roman reading of it had 16)"""
    while True:
        m = FACE.search(t)
        if not m:
            return t
        i, depth = m.end(), 1
        while i < len(t) and depth:
            if t[i - 1] != "\\":
                depth += {"{": 1, "}": -1}.get(t[i], 0)
            i += 1
        t = t[:m.start()] + t[m.end():i - 1] + t[i:]


def words(cs: list) -> list:
    """components (x0, y0, x1, y1, ...) in x order, split into words where the gap to the word so far exceeds the line's
    word gap: WORD_GAP of the median height, or the line's own split between letter and word gaps (Otsu's threshold over
    its gaps) where that is larger. A scan whose letters stand further apart than 0.35 of their height was cut into its
    letters (cam-cocuma87 p8 L20: 56 page words against 14 rendered)"""
    if not cs:
        return []
    cs = sorted(cs, key=lambda c: c[0])
    gap = WORD_GAP * sorted(c[3] - c[1] for c in cs)[len(cs) // 2]
    gaps, right = [], cs[0][2]
    for c in cs[1:]:
        gaps.append(c[0] - right)
        right = max(right, c[2])
    gap = max(gap, otsu(gaps))
    out = []
    for c in cs:
        if out and c[0] - max(x[2] for x in out[-1]) <= gap:
            out[-1].append(c)
        else:
            out.append([c])
    return out


def otsu(gs: list) -> float:
    """the threshold between a line's letter gaps and its word gaps: the cut of the sorted gaps with the largest
    between-class variance (Otsu); -inf with fewer than 4 gaps"""
    gs = sorted(gs)
    if len(gs) < 4:
        return float("-inf")
    n, tot = len(gs), sum(gs)
    best, cut, acc = -1.0, float("-inf"), 0.0
    for k in range(1, n):
        acc += gs[k - 1]
        m0, m1 = acc / k, (tot - acc) / (n - k)
        v = k * (n - k) * (m0 - m1) ** 2
        if v > best and gs[k] > gs[k - 1]:
            best, cut = v, (gs[k - 1] + gs[k]) / 2
    return cut


def latex_error(wd: str) -> str:
    """pdflatex's first error in the job's lines.log, or why there is none to read: a run that left no PDF and named
    no line (a write that failed, a run that was killed) says so on its NOT_SET lines"""
    try:
        with open(os.path.join(wd, "lines.log"), encoding="utf-8", errors="replace") as fh:
            return next((ln.strip() for ln in fh if ln.startswith("!")), "no error in lines.log")
    except OSError:
        return "no lines.log"


def placed(A: list, js: list, bs: list, c: tuple) -> tuple:
    """the box on the page a rendered component c of the line's components bs lands in by the line's map onto its page
    components A[js], by extent with x and y scaled separately (as `mapped` places a line it maps whole)"""
    return placer(A, js, bs)(c)


def placer(A: list, js: list, bs: list):
    """`placed` for many components of one line: its extents taken once (c -> box)"""
    if not js or not bs:
        return lambda c: (c[0], c[1], c[2], c[3])
    ax0, ay0 = min(A[j][0] for j in js), min(A[j][1] for j in js)
    ax1, ay1 = max(A[j][2] for j in js), max(A[j][3] for j in js)
    bx0, by0 = min(b[0] for b in bs), min(b[1] for b in bs)
    bx1, by1 = max(b[2] for b in bs), max(b[3] for b in bs)
    sx, sy = (ax1 - ax0) / max(bx1 - bx0, 1), (ay1 - ay0) / max(by1 - by0, 1)
    return lambda c: (ax0 + (c[0] - bx0) * sx - 2, ay0 + (c[1] - by0) * sy - 2, ax0 + (c[2] - bx0) * sx + 2,
                      ay0 + (c[3] - by0) * sy + 2)


def over_paper(A: list, q: tuple, picture: set) -> bool:
    """an invented component's box q on the page meets no page ink, or only picture ink (`picture`: the indices of A
    that are no text-like ink, a picture's stipple and figure ink): ink drawn over paper or over a
    picture, which no map of a correct line puts there (`judge_scan`'s cap leaves it out; coordinator 2026-12-25,
    amending 2026-11-28: the German inspection page lib:5c28dbfedd09 p207, a 491-character junk line over its edge
    strip, 115 findings charged 3)"""
    return all(j in picture for j, a in enumerate(A) if q[0] < a[2] and a[0] < q[2] and q[1] < a[3] and a[1] < q[3])


#: the line's warp (`line_warp`): a step off the extent map's diagonal costs WARP_STEP per column (a profile column
#: differs by 0 to 3), and the warp keeps within WARP_BAND of the line's median component width of that diagonal. A
#: free warp moves a wrong or inserted symbol onto the page's ink and hides it. Chosen on eqlists' ibm50 eye labels
#: (59cbdab, 193 displays, the same set it was measured on; a fresh sample is to confirm): findings on the 39 right
#: displays 225 -> 179 (on 22 -> 17 of them), findings per component AUC wrong/right 0.751 -> 0.835, inserted or
#: dropped symbols 0.914 -> 0.944 (WARP_STEP 0.02-0.2 and WARP_BAND 1-3 within 0.01 of each other)
WARP_STEP = 0.2
WARP_BAND = 2.0
#: a rendered component with no page component's centre in its box is still on ink where it meets a page component
#: this many times its own width: a degraded scan's blob of several letters (heldout2 NQ62459 p54), never one letter
BLOB_WIDTH = 1.5
#: a line whose x scale (page extent over rendered extent) is not within this factor of the page's (`page_scale`) is
#: not squeezed onto the page line: the warp keeps the page's scale, and what runs past the page
#: line lands on paper. The line set three times was squeezed onto one, every rendered letter on ink and the junk
#: unseen. Not tighter: ibm50's correct displays stand up to 1.48 times the page's text lines (0106213_page03), and
#: 1.25 put 27 more findings on its 39 right displays. Not the line's own y extent: a reading without ascenders (n, o
#: for b, d) looks short. Nor when the line's own letters (median heights) agree with its width: small print, not a
#: line too long (junkset 2fc6c736d22b-p19 L39, a footnote at 0.62 of the page's scale, stretched to it: 14 letters of
#: a right line invented on paper, 0.753 -> 0.958)
SCALE_SPREAD = 1.5
#: a page with this many judged lines takes its scale from their extents' median (`page_scale`)
PAGE_SCALE_LINES = 3
#: with fewer, a line whose width and height ratios agree within this factor says the scale (`page_scale`)
SCALE_AGREES = 1.25
#: a rendered component under this share of its line's median height (a dot, a comma) is placed in y by its word
SMALL_MARK = 0.5
#: the line warp's coarse pass compares cells of this many page columns, its fine pass column by column within two
#: cells of the coarse path (`line_warp`): the fine warp over the whole band made the scan judge 2.5 times slower
#: than before it, for no gain on an untuned page set (eqlists 50b, coordinator 2026-12-26)
WARP_CELL = 4


def cell_profile(flat, W: int, H: int, cols: list) -> list:
    """the profiles of cells of a line grid (H rows of W bytes, 0xFF ink), each cell a list of its columns (one may
    stand in several cells, or twice in one: a rendered column stretched to the page's scale): per cell its ink share
    (inked pixels over its columns' pixels), the topmost top and bottommost bottom of its ink as shares of H, top -1
    with none. One strided slice per distinct column"""
    seen = {}
    for c in {x for cell in cols for x in cell}:
        col = flat[c::W]
        seen[c] = (col.count(255), col.find(255), col.rfind(255))
    out = []
    for cell in cols:
        n, top, bot = 0, H, -1
        for x in cell:
            k, t, b = seen[x]
            if t >= 0:
                n += k
                top = t if t < top else top
                bot = b if b > bot else bot
        out.append((n / (len(cell) * H), top / H, bot / H) if bot >= 0 else (0.0, -1.0, -1.0))
    return out


_WARP_LIB = []


def _warp_lib():
    """build/libwarp.so (c/warp/warp.c) through ctypes, or None where it is not built"""
    if not _WARP_LIB:
        import ctypes
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "build", "libwarp.so")
        try:
            lib = ctypes.CDLL(path)
            P, I, D = ctypes.POINTER, ctypes.c_int, ctypes.c_double
            lib.warp_columns.restype = I
            lib.warp_columns.argtypes = [I, P(D), I, P(D), P(I), P(I), D, D, P(D), P(I), P(I)]
            _WARP_LIB.append((ctypes, lib))
        except OSError:
            _WARP_LIB.append(None)
    return _WARP_LIB[0]


def warp_columns(fr: list, fp: list, band: int, step: float, k: float | None = None, windows: list | None = None,
                 cells: list | None = None) -> list:
    """`_warp_columns_py`'s map, by build/libwarp.so where it is built: the same loop in C, byte-identical (the tests
    hold the two equal). The Python loop was a third of a scan page (ibm50, 12 pages: 1.36 of 4.14 s)"""
    got = _warp_lib()
    n, m = len(fr), len(fp)
    if got is None or not n or not m:
        return _warp_columns_py(fr, fp, band, step, k, windows, cells)
    ctypes, lib = got
    kk = m / n if k is None else k
    if windows is None:
        lo = [max(0, int(i * kk) - band) for i in range(n)]
        hi = [min(m, int(i * kk) + band + 1) for i in range(n)]
    else:
        lo, hi = [w[0] for w in windows], [w[1] for w in windows]
    D, I = ctypes.c_double, ctypes.c_int
    out, cl, nc = (D * n)(), (I * (2 * (n + m + 2)))(), I(0)
    if lib.warp_columns(n, (D * (3 * n))(*[v for c in fr for v in c]), m, (D * (3 * m))(*[v for c in fp for v in c]),
                        (I * n)(*lo), (I * n)(*hi), step, kk, out, cl, ctypes.byref(nc)):
        return _warp_columns_py(fr, fp, band, step, k, windows, cells)
    if cells is not None:
        cells.extend((cl[2 * t], cl[2 * t + 1]) for t in range(nc.value))
    return list(out)


def _warp_columns_py(fr: list, fp: list, band: int, step: float, k: float | None = None, windows: list | None = None,
                     cells: list | None = None) -> list:
    """the monotone map of rendered columns onto page columns (dynamic time warping of two profiles), within `band`
    columns of the diagonal j = k i (k: m / n, the two lines' extents, by default), a step off it costing `step`:
    [page column of each rendered column]. A rendered column whose diagonal runs past the page line keeps it.
    This is the scan judge's inner loop. One row of cells per rendered column, a list from its band's first page
    column, inf where no path reaches. A cell costs the profiles' difference: ink share, plus top and bottom where both
    columns have ink, plus 0.5 where only one has. A row's costs are one list: an empty rendered column's is a slice of
    one list for the page line, and a column equal to the one before (the 600 dpi line resampled to the page's scale:
    42% of them on ibm50 0106213_page03) takes the row before's, computing only the cells new to its band.
    `windows`, one (first, last + 1) page column per rendered column, replaces the band; `cells`, a list, receives
    the path's cells (rendered, page column): the two passes of a coarse-to-fine warp (`line_warp`)"""
    n, m = len(fr), len(fp)
    k = m / n if k is None else k
    INF = float("inf")
    P0, P1, P2 = [b[0] for b in fp], [b[1] for b in fp], [b[2] for b in fp]
    # an empty rendered column against page column j: abs(0.0 - P0[j]), plus 0.5 where the page column has ink
    CE = [P0[j] + 0.5 if P1[j] >= 0 else P0[j] + 0.0 for j in range(m)]

    def costs(a, lo, hi):
        a0, a1, a2 = a
        if a1 < 0:
            return CE[lo:hi]
        out = []
        for j in range(lo, hi):
            b1 = P1[j]
            e = abs(a0 - P0[j])
            out.append(e + 0.5 if b1 < 0 else e + (abs(a1 - b1) + abs(a2 - P2[j])))
        return out

    D, back, LO = [], [], []
    pc, plo_c, pa = None, 0, None
    for i in range(n):
        if windows is None:
            d0 = int(i * k)
            lo, hi = max(0, d0 - band), min(m, d0 + band + 1)
        else:
            lo, hi = windows[i]
        a = fr[i]
        if hi <= lo:
            C = []
        elif pc is not None and a == pa and plo_c <= lo:
            keep = pc[lo - plo_c:]                   # the row before's costs over this band, the rest computed
            C = keep[:hi - lo] + costs(a, lo + len(keep), hi) if len(keep) < hi - lo else keep[:hi - lo]
        else:
            C = costs(a, lo, hi)
        pc, plo_c, pa = C, lo, a
        row, how = [], []
        if i:
            prow, plo = D[i - 1], LO[i - 1]
            # ext[q] is the row before's cell at page column plo - 1 + q, inf beyond it
            ext = [INF] + prow + [INF] * max(1, hi - plo - len(prow) + 1)
        else:
            plo, ext = lo, [INF] * (hi - lo + 2)
        left = INF
        for t in range(hi - lo):
            j = lo + t
            if i == 0 and j == 0:
                left = C[0]
                row.append(left); how.append(0)
                continue
            u = j - plo
            best = ext[u] if u >= 0 else INF
            h = 1 if best < INF else 0               # diagonal
            v = (ext[u + 1] if u + 1 >= 0 else INF) + step
            if v < best:
                best, h = v, 2                       # rendered column advances alone
            v = left + step
            if v < best:
                best, h = v, 3                       # page column advances alone
            left = best + C[t] if h else INF
            row.append(left); how.append(h)
        D.append(row); back.append(how); LO.append(lo)
    hit = collections.defaultdict(list)
    i = max((i for i in range(n) if any(v < INF for v in D[i])), default=-1)
    if i < 0:
        return [x * k for x in range(n)]
    lo = LO[i]
    j = min((lo + t for t, v in enumerate(D[i]) if v < INF), key=lambda j: D[i][j - lo] + step * abs(j - min(m - 1, int(i * k))))
    while True:
        hit[i].append(j)
        if cells is not None:
            cells.append((i, j))
        h = back[i][j - LO[i]]
        if i == 0 and j == 0:
            break
        if h == 1:
            i, j = i - 1, j - 1
        elif h == 2:
            i -= 1
        else:
            j -= 1
    return [sum(hit[x]) / len(hit[x]) if x in hit else x * k for x in range(n)]


def page_scale(A: list, todo: list) -> float | None:
    """the page's scale, page px per rendered px (`todo`: (line, page components, rendered components, ...)): the
    median over its judged lines of their extents' ratio, where it has PAGE_SCALE_LINES of them; else over those whose
    width and height ratios agree (ibm50f, 9 pages of one or two displays: 0.84 to 1.2 of each other); else its letters'
    heights, the median height of the page components under its lines over that of their rendered ones. A line's
    extents follow the reading (one three times too long squeezes its own ratio), so a page of one line has no
    other line to stand against; letter heights follow the scan, whose broken letters halve them (ibm50
    0112253_page15: 168 page components against 79 rendered, heights 0.49 against extents 1.05, every line
    guarded); None with no line"""
    ratio = lambda js, B, a, b: ((max(A[j][b] for j in js) - min(A[j][a] for j in js))
                                 / max(max(c[b] for c in B) - min(c[a] for c in B), 1))
    wh = [(ratio(js, B, 0, 2), ratio(js, B, 1, 3)) for _, js, B, *_ in todo if js and B]
    if len(wh) < PAGE_SCALE_LINES:
        wh = [(w, h) for w, h in wh if h and 1 / SCALE_AGREES <= w / h <= SCALE_AGREES]
    r = sorted(w for w, _ in wh)
    if r:
        return r[len(r) // 2]
    ha = sorted(A[j][3] - A[j][1] for _, js, B, *_ in todo for j in js)
    hb = sorted(c[3] - c[1] for _, js, B, *_ in todo for c in B)
    return ha[len(ha) // 2] / max(hb[len(hb) // 2], 1) if ha and hb else None


def line_map(rend: bytes, sw: int, grid, W: int, H: int, xs: list, band: int) -> list:
    """`_line_map_py`'s map, by build/libwarp.so (c/warp/warp.c line_map) where it is built: profiles, both passes and
    the windows in one C call, byte-identical (the tests hold the two equal). Around the C loop, the Python of the
    line warp was 0.69 s of a 2.8 s scan page (ibm50, 12 pages), its profiles half of that"""
    got = _clib("libwarp.so", "line_map", lambda c: c.c_int,
                [lambda c: c.c_char_p, lambda c: c.c_int, lambda c: c.c_char_p, lambda c: c.c_int, lambda c: c.c_int,
                 lambda c: c.POINTER(c.c_int), lambda c: c.c_int, lambda c: c.c_int, lambda c: c.c_int,
                 lambda c: c.c_double, lambda c: c.POINTER(c.c_double)])
    Wr = len(xs)
    if got is not None:
        ctypes, fn = got
        f = (ctypes.c_double * Wr)()
        if fn(bytes(rend), sw, bytes(grid), W, H, (ctypes.c_int * Wr)(*xs), Wr, WARP_CELL, band, WARP_STEP, f) == 0:
            return list(f)
    return _line_map_py(rend, sw, grid, W, H, xs, band)


def _line_map_py(rend: bytes, sw: int, grid, W: int, H: int, xs: list, band: int) -> list:
    """the page column of each of the Wr = len(xs) page-scale columns of a rendered line (rend, sw x H bytes; xs: the
    rendered column each stands for) on the page line (grid, W x H bytes): a coarse warp of cells of WARP_CELL columns
    within `band` cells, then a fine one column by column within its path's projection"""
    Wr = len(xs)
    s, path = WARP_CELL, []
    # coarse: the two lines in cells of s columns, within the band; fine: column by column, within two cells of the
    # coarse path's cells (FastDTW's projection; one cell was too few for a double bar), so the windows meet
    warp_columns(cell_profile(rend, sw, H, [xs[x:x + s] for x in range(0, Wr, s)]),
                 cell_profile(grid, W, H, [range(x, min(W, x + s)) for x in range(0, W, s)]),
                 band, WARP_STEP, 1.0, cells=path)
    win = [[W, 0] for _ in range(Wr)]
    for ci, cj in path:
        lo, hi = max(0, (cj - 2) * s), min(W, (cj + 3) * s)
        for x in range(ci * s, min(Wr, (ci + 1) * s)):
            w = win[x]
            w[0], w[1] = min(w[0], lo), max(w[1], hi)
    for x in range(Wr):                              # a row the coarse path never reached stays unreached: its
        if win[x][0] >= win[x][1]:                   # diagonal ran past the page line, and it keeps it (onto paper)
            win[x] = [0, 0]
    f = warp_columns(cell_profile(rend, sw, H, [[x] for x in xs]), cell_profile(grid, W, H, [[x] for x in range(W)]),
                     0, WARP_STEP, 1.0, [tuple(w) for w in win])
    return f


#: where fewer of a line's rendered letters than this share stand on page ink of their own size, the line may break
#: elsewhere than the page's: it is also mapped without its outer words (`line_warp`). It saves time only, HOLDS_MORE decides:
#: lines broken as the page's hold 0.69 to 1.0, lines broken a word off 0.49 (0001113_page01) to 0.76 (a short word)
LINE_HOLDS = 0.9
#: and such a map is taken where it holds this share of the letters more, and this share of them all
HOLDS_MORE, HOLDS_LEAST = 0.15, 0.5
#: how many words may be left out at an end
OUTER_WORDS = 3


def on_ink(ink: list, B: list, at, scale: float, centred: bool = False) -> int:
    """how many rendered components stand on a component of the page's ink of their own size, within a quarter and 2 px;
    centred: its centre too, so that a letter on its neighbour's ink does not count"""
    xs = sorted((a[0] + a[2], k) for k, a in enumerate(ink))
    n = 0
    for c in B:
        q = at(c)
        w, h = (c[2] - c[0]) * scale, (c[3] - c[1]) * scale
        for k in range(bisect.bisect_left(xs, (2 * q[0], -1)), len(xs)):
            x, j = xs[k]
            if x > 2 * q[2]:
                break
            a = ink[j]
            if centred and abs((a[0] + a[2]) / 2 - (q[0] + q[2]) / 2) > w / 4 + 2:
                continue
            if (q[1] <= (a[1] + a[3]) / 2 <= q[3] and abs(a[2] - a[0] - w) <= w / 4 + 2 and abs(a[3] - a[1] - h) <= h / 4 + 2):
                n += 1
                break
    return n


#: a piece of a line keeps this many of its best places (`piece_warp`), and a place costs PIECE_MOVE letters per letter height
#: that it lies off the piece before
PIECE_PLACES, PIECE_MOVE = 12, 0.05
#: the pieces' map is taken where it holds this share of the letters more
PIECES_MORE = 0.05
PIECE_SCALES = (1, 0.97, 1.03, 0.94, 1.06)


def piece_warp(ink: list, B: list, at, scale: float):
    """c -> page box, each word of the rendered line (`words`) a rigid piece at the page's scale, set where most of its letters
    stand on ink of their own size, in the reading's order; y as in the map `at`. A print's gaps are wider than the reading's
    (an eqnarray's, a \\quad's), and one map from end to end stretched the letters with them, beside their ink (2027-01-01: the
    three displays of ibm50c, right by truth, with the most findings). None where a piece has no place"""
    ws = [w for w in words(B) if w]
    high = max(1, sorted(a[3] - a[1] for a in ink)[len(ink) // 2]) if ink else 1
    if len(ws) < 2 or not ink:
        return None
    box = {id(c): at(c) for c in B}
    rows = []                                        # per piece its places: (letters on ink, offset, left, right)
    for w in ws:
        fit = collections.Counter()
        for c in w:
            q, cw, ch = box[id(c)], (c[2] - c[0]) * scale, (c[3] - c[1]) * scale
            for a in ink:
                if (q[1] <= (a[1] + a[3]) / 2 <= q[3] and abs(a[2] - a[0] - cw) <= cw / 4 + 2
                        and abs(a[3] - a[1] - ch) <= ch / 4 + 2):
                    fit[round(((a[0] + a[2]) / 2 - (c[0] + c[2]) / 2 * scale) / 4)] += 1
        near = {k: fit[k - 1] + fit[k] + fit[k + 1] for k in fit}
        x0, x1 = min(c[0] for c in w) * scale, max(c[2] for c in w) * scale
        best = sorted(near, key=lambda k: -near[k])[:PIECE_PLACES]
        rows.append([(min(near[k], len(w)), 4 * k, 4 * k + x0, 4 * k + x1) for k in best])
    state = [(0.0, None, float("-inf"), ())]         # (score, offset, right edge, the offsets so far; None: no ink of its own)
    for cand in rows:
        new = [(s, o, e, path + (None,)) for s, o, e, path in state]
        for n, off, x0, x1 in cand:
            before = [(s + n - (0 if o is None else PIECE_MOVE * abs(off - o) / high), path)
                      for s, o, e, path in state if x0 >= e - high / 4]
            if before:
                v, path = max(before, key=lambda t: t[0])
                new.append((v, off, x1, path + (off,)))
        state = sorted(new, key=lambda t: -t[0])[:4 * PIECE_PLACES]
    offs = list(state[0][3])
    known = [k for k, o in enumerate(offs) if o is not None]
    if not known:
        return None
    offs = [o if o is not None else offs[min(known, key=lambda j: abs(j - k))] for k, o in enumerate(offs)]
    off = {id(c): o for w, o in zip(ws, offs) for c in w}
    return lambda c: (off[id(c)] + c[0] * scale - 2, box[id(c)][1], off[id(c)] + c[2] * scale + 2, box[id(c)][3])


def line_warp(A: list, js: list, B: list, page_mask, snip_mask, scale: float | None = None, light=None, pieces: bool = False):
    """c -> the page box of rendered component c (`_line_warp`), for a line that breaks where the page's does. A reading that
    ends its line a word early, or has the next line's first word, has every letter right and the line's ends wrong: one
    map from end to end shifted them all (0001113_page01 L23, read by gemma4; coordinator 2027-01-01). So where the map
    does not hold, the line is mapped without up to OUTER_WORDS words of the page's or of its own at one end. What is
    left out is charged as before: page words as missing ink, its own as ink beside the line. light(): the page's components at
    a lighter cut, asked for only where the line does not hold at the page's own, where a scan's letters are whole (at 128 that page had 130 pieces for a line's 66): they say which letters
    stand on ink, and where its words are"""
    at = _line_warp(A, js, B, page_mask, snip_mask, scale)
    if not scale or not light or len(B) < 8 or not js:
        return at
    holds = 1 if pieces else LINE_HOLDS              # a display with one letter off its ink may be a map off, too
    x0, y0, x1, y1 = (f(A[j][k] for j in js) for k, f in enumerate((min, min, max, max)))
    if on_ink([A[j] for j in js], B, at, scale) >= holds * len(B):
        return at
    ink = [a for a in light() if x0 - 3 <= a[0] and a[2] <= x1 + 3 and y0 <= (a[1] + a[3]) / 2 <= y1]
    best = on_ink(ink, B, at, scale)
    if best >= holds * len(B):
        return at
    need = max(best + HOLDS_MORE * len(B), HOLDS_LEAST * len(B))
    wa, wb = words(ink), words(B)
    tries = []
    for k in range(1, OUTER_WORDS + 1):
        if len(wa) > k + 1:
            tries += [(wa[k:], wb), (wa[:-k], wb)]
        if len(wb) > k + 1:
            tries += [(wa, wb[k:]), (wa, wb[:-k])]
    for pa, pb in tries:
        ja, b = js, [c for w in pb for c in w]
        if pa is not wa:
            px0, px1 = min(c[0] for c in pa[0]) - 2, max(c[2] for c in pa[-1]) + 2
            ja = [j for j in js if px0 <= (A[j][0] + A[j][2]) / 2 <= px1]
            if not ja:
                continue
        part = _line_warp(A, ja, b, page_mask, snip_mask, scale)
        bx0, bx1 = min(c[0] for c in b), max(c[2] for c in b)
        ax0, ax1 = min(A[j][0] for j in ja), max(A[j][2] for j in ja)
        beside = placer(A, ja, b)

        def whole(c, part=part, bx0=bx0, bx1=bx1, ax0=ax0, ax1=ax1, beside=beside):
            if bx0 <= c[0] and c[2] <= bx1:
                return part(c)
            q = beside(c)                            # a word left out: beside the line, at the page's scale
            x = ax1 + (c[0] - bx1) * scale if c[2] > bx1 else ax0 - (bx0 - c[0]) * scale
            return (x - 2, q[1], x + (c[2] - c[0]) * scale + 2, q[3])
        n = on_ink(ink, B, whole, scale)
        if n >= need and n > best:
            best, at = n, whole
            if best >= holds * len(B):
                break
    if pieces and best < holds * len(B):
        most = on_ink(ink, B, at, scale, True) + max(1, PIECES_MORE * len(B))
        for f in PIECE_SCALES:                       # the page's scale is a median: a line may stand a little off it
            part = piece_warp(ink, B, at, f * scale)
            n = on_ink(ink, B, part, f * scale, True) if part else 0
            if n >= most:
                at, most = part, n + 1
    return at


def _line_warp(A: list, js: list, B: list, page_mask, snip_mask, scale: float | None = None):
    """c -> the page box of rendered component c: x by the warp of the rendered line's column profile onto the page
    line's (the page's own components only, a neighbour line's ascender left out), y by the line's extent map"""
    if not js or not B:
        return lambda c: placed(A, js, B, c)
    ax0, ay0 = min(A[j][0] for j in js), min(A[j][1] for j in js)
    ax1, ay1 = max(A[j][2] for j in js), max(A[j][3] for j in js)
    bx0, by0 = min(c[0] for c in B), min(c[1] for c in B)
    bx1, by1 = max(c[2] for c in B), max(c[3] for c in B)
    W, H = ax1 - ax0, ay1 - ay0
    if W < 2 or H < 2:
        return lambda c: placed(A, js, B, c)
    grid = bytearray(W * H)
    pw, pd = page_mask.width, page_mask.data
    spans = collections.defaultdict(list)            # its components' boxes, copied from the page: per row, their union
    for j in js:
        x0, y0, x1, y1 = A[j][:4]
        for y in range(y0, y1):
            spans[y].append((x0, x1))
    for y, sp in spans.items():
        sp.sort()
        base, at = y * pw, (y - ay0) * W - ax0
        x0, x1 = sp[0]
        for u0, u1 in sp[1:] + [(pw + 1, pw + 1)]:
            if u0 > x1:
                grid[at + x0: at + x1] = pd[base + x0: base + x1]
                x0, x1 = u0, u1
            else:
                x1 = max(x1, u1)
    sw, sh, sd = max(bx1 - bx0, 1), max(by1 - by0, 1), snip_mask.data
    sx = W / sw
    ha, hb = sorted(A[j][3] - A[j][1] for j in js), sorted(c[3] - c[1] for c in B)
    own = ha[len(ha) // 2] / max(hb[len(hb) // 2], 1)    # the line's own letters, page over rendered
    if scale and not scale / SCALE_SPREAD <= sx <= scale * SCALE_SPREAD and not own / SCALE_SPREAD <= sx <= own * SCALE_SPREAD:
        sx = scale                                   # the page's own scale: a line too long or short keeps its width
    Wr = max(2, int(sw * sx))
    snw = snip_mask.width                            # the rendered line, its rows resampled to the page line's height
    rend = b"".join(sd[(by0 + min(sh - 1, y * sh // H)) * snw + bx0: (by0 + min(sh - 1, y * sh // H)) * snw + bx0 + sw]
                    for y in range(H))
    ws = sorted(A[j][2] - A[j][0] for j in js)
    xs = [min(sw - 1, int(x / sx)) for x in range(Wr)]   # its columns stretched to the page's scale
    f = line_map(rend, sw, grid, W, H, xs, max(3, int(WARP_BAND * ws[len(ws) // 2])) // WARP_CELL + 1)

    col = lambda x: ax0 + f[min(Wr - 1, max(0, int((x - bx0) * sx)))]
    # a small mark's y by its word: the page components whose centres lie under a rendered word's warped columns, its
    # extents mapped onto theirs. One y map for the line put an i's dot and a comma below the page's wherever a script
    # raised the rendered line's top (ibm50 0205188_page02 L28: 32 dots missing, each invented beside its own). Only
    # a mark under SMALL_MARK of the line's median height: a word's map also lifted a script set at the wrong height
    # onto the page's (ibm50 eye-pos: 105 -> 101 of 160 errors hit, script level among them)
    hb = sorted(c[3] - c[1] for c in B)
    small = SMALL_MARK * hb[len(hb) // 2]
    ymap = {}
    for w in words(B):
        if all(c[3] - c[1] >= small for c in w):
            continue
        x0, x1 = col(min(c[0] for c in w)), col(max(c[2] for c in w))
        jw = [j for j in js if x0 <= (A[j][0] + A[j][2]) / 2 <= x1]
        for c in w:
            if c[3] - c[1] < small and jw:
                ymap[id(c)] = (jw, w)

    maps = {}                                        # one placer per word that places a small mark, one for the line

    def at(c):
        jw, w = ymap.get(id(c), (js, B))
        if id(w) not in maps:
            maps[id(w)] = placer(A, jw, w)
        q = maps[id(w)](c)
        x1 = min(Wr - 1, max(int((c[0] - bx0) * sx), int((c[2] - bx0) * sx) - 1))
        return (col(c[0]) - 2, q[1], ax0 + f[x1] + 3, q[3])
    return at


#: a row of a reading's display stands for a row of the page only where their heights agree within this factor at the
#: page's scale (`row_parts`); else the line keeps one map, and a reading with a row too few or in the wrong order is
#: not stretched onto the page's. Chosen on 24 open pages of ibm50c, d and f (not held out): 41 of 42 right rows stand within
#: 0.84-1.24, one at 0.63 (TeX's \\bigg brace is higher than the page's); a row missing of three costs 0.157 with it,
#: 0.072 without
ROW_SPREAD = 2.0


def row_cuts(boxes: list, n: int) -> list | None:
    """where n rows of components part: the middles of the n - 1 widest white bands across them all, top to bottom;
    None with fewer bands"""
    bands, bottom = [], None
    for c in sorted(boxes, key=lambda c: c[1]):
        if bottom is not None and c[1] > bottom:
            bands.append((c[1] - bottom, (c[1] + bottom) / 2))
        bottom = c[3] if bottom is None else max(bottom, c[3])
    return sorted(y for _, y in sorted(bands, reverse=True)[:n - 1]) if len(bands) >= n - 1 else None


#: a component this share of a display's height or more is a bracket beside its rows, no row's ink: no gap is lost for it
TALL = 0.6


def low(boxes: list) -> list:
    """the components without the brackets that stand beside several rows"""
    high = max(c[3] for c in boxes) - min(c[1] for c in boxes)
    return [c for c in boxes if c[3] - c[1] < TALL * high]


def touching_cuts(boxes: list, heights: list) -> list | None:
    """where rows part that leave no white band: the cuts with the least sum of page px that the rows are off the heights
    and that the cuts stand inside components (from the nearer end: a tilde's tip costs little, a letter's middle much)"""
    ends = sorted({c[1] for c in boxes} | {c[3] for c in boxes})
    ys = [(a + b) / 2 for a, b in zip(ends, ends[1:])]
    cross = {y: sum(min(y - c[1], c[3] - y) for c in boxes if c[1] < y < c[3]) for y in ys}
    best = {ends[0]: (0, [])}                         # {where the rows so far end: (their cost, the cuts)}
    for h in heights[:-1]:
        best = {y: min((cost + abs(y - at - h) + cross[y], cuts + [y]) for at, (cost, cuts) in best.items() if at < y)
                for y in ys if y > min(best)}
        if not best:
            return None
    return min((cost + abs(ends[-1] - at - heights[-1]), cuts) for at, (cost, cuts) in best.items())[1]


def row_parts(text: str, A: list, js: list, B: list, scale: float | None) -> list:
    """[(page components, rendered components)] of a line's rows, each mapped as a line of its own; [(js, B)] for a
    line of one row. A reading of n rows (`judge.display_rows`) states no row pitch: TeX's is the judge's, and on a
    page with its rows farther apart one map over all of them stretched the letters with the gaps, and one column
    profile over all of them followed no row (coordinator 2027-01-01). amsmath keeps \\lineskip and \\jot between rows,
    more than stands inside a fraction or over a limit, so the widest white bands are the row gaps on both sides.
    How many rows, in what order and what is in them stays the reading's"""
    from . import judge as J
    got = J.display_rows(text) if js and B and scale else None
    n = len(got[3]) + 1 if got else 1
    yb = row_cuts(low(B), n) if n > 1 else None
    if not yb:
        return [(js, B)]
    rows = [([], []) for _ in range(n)]
    for c in B:
        rows[bisect.bisect(yb, (c[1] + c[3]) / 2)][1].append(c)
    high = lambda cs: max(c[3] for c in cs) - min(c[1] for c in cs)
    ink = low([A[j] for j in js])
    if not ink or not all(b for _, b in rows):
        return [(js, B)]
    ya = row_cuts(ink, n) or touching_cuts(ink, [scale * high(b) for _, b in rows])
    if not ya:
        return [(js, B)]
    for j in js:
        rows[bisect.bisect(ya, (A[j][1] + A[j][3]) / 2)][0].append(j)
    tall = {j for j in js if A[j] not in ink}
    for ja, b in rows:
        ja = [j for j in ja if j not in tall]
        if not ja or not 1 / ROW_SPREAD <= high([A[j] for j in ja]) / max(scale * high(b), 1) <= ROW_SPREAD:
            return [(js, B)]
    return rows


def centred(A: list, js: list, q: tuple) -> list:
    """the page components of js whose centres lie in box q"""
    return [j for j in js if q[0] <= (A[j][0] + A[j][2]) / 2 < q[2] and q[1] <= (A[j][1] + A[j][3]) / 2 < q[3]]


#: the cuts at which ink that is missing or broken at the page's own is looked for (`pale_ink`)
PALE_CUTS = (170, 200)
#: how far, in px at 300 dpi, such ink may stand from the rendered component's box, and differ from its size beside a quarter
PALE_PAD = 3


def pale_ink(c: tuple, q: tuple, light: list, scale: float, holes: bool) -> list:
    """the components at a lighter cut that are the rendered component c: centred in its page box q, of its size at the page's
    scale and, asked for, with its holes. A thin bar or an i's dot is gone at the page's own cut and was "invented" on its
    own ink; an e whose bar is pale falls into pieces there and has no hole (2027-01-01: 6 of 20 sampled findings on right
    displays, and the e under 6 of 16 planted c)"""
    w, h = (c[2] - c[0]) * scale, (c[3] - c[1]) * scale
    return [a for a in light if q[0] - PALE_PAD <= (a[0] + a[2]) / 2 <= q[2] + PALE_PAD
            and q[1] - PALE_PAD <= (a[1] + a[3]) / 2 <= q[3] + PALE_PAD
            and abs(a[2] - a[0] - w) <= w / 4 + PALE_PAD and abs(a[3] - a[1] - h) <= h / 4 + PALE_PAD
            and (not holes or a[4] == c[4])]


def of_size(a: tuple, c: tuple, scale: float) -> bool:
    """a page component of the rendered one's size at the page's scale, within a quarter and 2 px (as `on_ink`)"""
    w, h = (c[2] - c[0]) * scale, (c[3] - c[1]) * scale
    return abs(a[2] - a[0] - w) <= w / 4 + 2 and abs(a[3] - a[1] - h) <= h / 4 + 2


#: a superfluous sign is at least this high or wide, px at 300 dpi, and none where unclaimed ink of its size stands within
#: this many of the line's letter heights beside it (`superfluous`)
SUPERFLUOUS_MIN, SPARE_NEAR = 10, 2


def superfluous(A: list, js: list, mapped: list, glyphs: list, scale: float, light: list) -> set:
    """ids of the rendered components with no ink of their own: every page component under one is another character's, of that
    one's size and not of its own. A sign too many lands on its neighbour's ink (a + on a printed =) and cost nothing. Two
    printed letters that touch are one component of neither's size, and both keep it. Where ink of its size that no character
    of that size stands on is near, the map is off and the sign is there (0207058_page11, a right S_hi set on a parenthesis)"""
    fit = collections.defaultdict(set)               # a page component -> the characters (glyph boxes) on it that it fits
    of = {id(c): char_box(glyphs, c) for c, _ in mapped}
    for c, (kind, _, j) in mapped:
        for x in j if kind != "invented" else ():
            if of_size(A[x], c, scale):
                fit[x].add(of[id(c)])
    hs = sorted(A[x][3] - A[x][1] for x in js)
    reach = SPARE_NEAR * hs[len(hs) // 2] if hs else 0
    mid = lambda a: ((a[0] + a[2]) / 2, (a[1] + a[3]) / 2)
    taken = [A[x] for x in fit]                      # ink is claimed by a character of its size only
    free = [a for a in [A[x] for x in js if x not in fit] + list(light)
            if not any(abs(mid(a)[0] - mid(b)[0]) + abs(mid(a)[1] - mid(b)[1]) < 6 or
                       b[0] <= mid(a)[0] <= b[2] and b[1] <= mid(a)[1] <= b[3] for b in taken)]
    out = set()
    for c, (kind, q, j) in mapped:
        if (kind == "ok" and j and of[id(c)] is not None and max(c[2] - c[0], c[3] - c[1]) * scale >= SUPERFLUOUS_MIN
                and all(fit[x] - {of[id(c)], None} and not of_size(A[x], c, scale) for x in j)):
            m = mid(q)
            if not any(of_size(a, c, scale) and abs(mid(a)[0] - m[0]) <= reach and abs(mid(a)[1] - m[1]) <= reach / 2 for a in free):
                out.add(id(c))
    return out


def warped(A: list, js: list, c: tuple, q: tuple, sole: set | None = None) -> tuple:
    """rendered component c at page box q, by `mapped`'s rules: ("invented", q, []) with no page component's centre
    in q (nor a blob BLOB_WIDTH times wider under it), ("holes", its holes, [j]) over one page component whose hole
    count differs or over several with more holes together than it has (counting those no other rendered component of
    the line holds, `sole`: a % sign's slash holds its circles' centres, and they have their own), else ("ok", q,
    under). A glyph a scan broke into pieces has no more holes in them than it has; several letters under one
    rendered glyph do: the LaTeX logo typed for a printed "\\LaTeX{} % logo", stretched 1.48 times onto the typewriter
    line, covered it at residual 0"""
    under = centred(A, js, q)
    if not under:
        w = q[2] - q[0] - 4
        under = [j for j in js if q[0] < A[j][2] and A[j][0] < q[2] and q[1] < A[j][3] and A[j][1] < q[3]
                 and A[j][2] - A[j][0] >= BLOB_WIDTH * max(w, 1)]
        return ("ok", q, under) if under else ("invented", q, [])
    if len(under) == 1 and A[under[0]][4] != c[4]:
        return "holes", c[4], under
    if len(under) > 1 and sole is not None and sum(A[j][4] for j in under if j in sole) > c[4]:
        return "holes", c[4], under              # several letters, not one broken glyph's pieces (`warped`)
    return "ok", q, under


#: a page component smaller than this (px at 300 dpi) carries no shape worth a label (dots, specks)
SHAPE_MIN = 6
#: like-sized: heights within this ratio are compared (the nearest neighbour is looked for among them only)
SHAPE_BAND = 1.25


def char_boxes(pdf: str, page: int, last: int | None = None):
    """the characters of one snippet page with their boxes in SNIP_DPI px and their font: [(char, x0, y0, x1, y1, font)];
    with `last`, of pages page to last in one mutool run, {page: [...]} (one run per line was a fifth of a scan page:
    ibm50, 12 pages, 0.94 of 5.07 s)"""
    if not pdf or not os.path.exists(pdf):
        return [] if last is None else {}
    from . import judge as J
    k = SNIP_DPI / 72
    got = [[(c[0], c[3] * k, c[4] * k, c[5] * k, c[6] * k, c[7]) for c in cs]
           for cs in J.chars(pdf, page, page if last is None else last)]
    return got[0] if last is None else dict(zip(range(page, last + 1), got))


def char_of(glyphs: list, c, field: int = 0) -> str | None:
    """the character a rendered component belongs to (field 5: its font): the smallest glyph box holding its centre
    (+1 px)"""
    cx, cy = (c[0] + c[2]) / 2, (c[1] + c[3]) / 2
    hit = [g for g in glyphs if g[1] - 1 <= cx <= g[3] + 1 and g[2] - 1 <= cy <= g[4] + 1]
    return min(hit, key=lambda g: (g[3] - g[1]) * (g[4] - g[2]))[field] if hit else None


def char_box(glyphs: list, c) -> tuple | None:
    """the glyph box a rendered component belongs to, `char_of`'s, by which two characters of one name are told apart"""
    cx, cy = (c[0] + c[2]) / 2, (c[1] + c[3]) / 2
    hit = [g for g in glyphs if g[1] - 1 <= cx <= g[3] + 1 and g[2] - 1 <= cy <= g[4] + 1]
    return tuple(min(hit, key=lambda g: (g[3] - g[1]) * (g[4] - g[2]))[1:5]) if hit else None


def main_bodies(glyphs: list, B: list) -> set:
    """the rendered components that label the page ink under them: a character's only piece, or its largest piece where
    that spans MAIN_SPAN of the height of all its pieces (an i's stem, a j's). A detached piece labels nothing: an i's
    dot labelled "i" stood nearest to every period, comma and colon on a display, and each was a shape finding (ibm50 39
    right displays: 13 of the 28 with a finding had shape findings alone, ". i" the commonest pair). Nor does a part of a
    character made of like parts: a semicolon's comma labelled ";" beside every comma (", ;" on a correct line), a
    colon's dot, an equals sign's bar -- each spans half its character or less"""
    pieces = collections.defaultdict(list)
    for c in B:
        cx, cy = (c[0] + c[2]) / 2, (c[1] + c[3]) / 2
        hit = [g for g in glyphs if g[1] - 1 <= cx <= g[3] + 1 and g[2] - 1 <= cy <= g[4] + 1]
        if hit:
            pieces[id(min(hit, key=lambda g: (g[3] - g[1]) * (g[4] - g[2])))].append(c)
    out = set()
    for ps in pieces.values():
        big = max(ps, key=lambda c: (c[2] - c[0]) * (c[3] - c[1]))
        span = max(c[3] for c in ps) - min(c[1] for c in ps)
        if len(ps) == 1 or big[3] - big[1] >= MAIN_SPAN * span:
            out.add(id(big))
    return out


#: a character's largest piece labels the ink under it when it spans this share of the height of all its pieces: an i's
#: stem 22 of 31 px at 300 dpi; a semicolon's comma 25 of 52, a colon's dot 9 of 36, an equals sign's bar 4 of 13
MAIN_SPAN = 0.6


#: the set bits of an int: int.bit_count where there is one (3.10), else bin's
_ONES = getattr(int, "bit_count", None) or (lambda x: bin(x).count("1"))


def _shape_of(A: list, mask, j: int, feats: dict) -> tuple:
    """component j's (12 x 12 bitmap, aspect): classify's normalise of its box's rows, width over height; each page
    component once (ALGORITHM.md), whoever asks first: swaps, the shape test, page fit"""
    f = feats.get(j)
    if f is None:
        x0, y0, x1, y1 = A[j][:4]
        f = feats[j] = (_normalise_box(mask, x0, y0, x1, y1), (x1 - x0) / max(y1 - y0, 1))
    return f


def _normalise_box(mask, x0: int, y0: int, x1: int, y1: int) -> int:
    """classify.normalise of the mask's box [x0, x1) x [y0, y1): by build/libshape.so (c/shape/shape.c) on the page
    mask itself where it is built, else by classify on the crop (the oracle; tests-c/test_shape.py)"""
    from . import classify
    got = _clib("libshape.so", "shape_normalise", lambda c: c.c_long,
                [lambda c: c.c_char_p, lambda c: c.c_int, lambda c: c.c_int, lambda c: c.POINTER(c.c_int),
                 lambda c: c.c_long, lambda c: c.c_int, lambda c: c.POINTER(c.c_uint64)])
    if got is not None and isinstance(mask.data, bytes):
        ctypes, fn = got
        out = (ctypes.c_uint64 * 3)()
        if fn(mask.data, mask.width, mask.height, (ctypes.c_int * 4)(x0, y0, x1, y1), 1, classify.GRID, out) == 1:
            return out[0] | out[1] << 64 | out[2] << 128
    from .raster import InkMask
    rows = [mask.data[y * mask.width + x0: y * mask.width + x1] for y in range(y0, y1)]
    return classify.normalise(InkMask(b"".join(rows), x1 - x0, y1 - y0))


def disagreements(A: list, said: dict, mask, feats: dict | None = None) -> list:
    """the page components whose reading contradicts the page's own shapes: of the components the reading set exactly
    one character on (SHAPE_MIN px and up), each one's nearest like-sized neighbour -- 12 x 12 bitmaps (classify's
    normalise), Hamming distance plus 20 x the aspect difference -- carries another character, strictly nearer than its
    own character's nearest; a character set once on the page is not judged (it has no class of its own). Returns
    ([(component, its nearest neighbour)], the number of labelled components compared) Leave-one-out 1-NN
    over the page's own labelled shapes: Document Image Decoding's templates from the image itself, in their
    cheapest form."""
    lab, feat, bandof = _shape_features(A, said, mask, {} if feats is None else feats)
    return _shape_nearest(lab, feat, bandof, said), len(lab)


def _shape_features(A: list, said: dict, mask, feats: dict) -> tuple:
    """the labelled components (one character set on them, SHAPE_MIN px and up), each one's (12 x 12 bitmap, aspect)
    and size band"""
    lab = [j for j, s in said.items() if len(s) == 1 and A[j][3] - A[j][1] >= SHAPE_MIN]
    feat, bandof = {}, {}
    for j in lab:
        feat[j] = _shape_of(A, mask, j, feats)
        bandof[j] = int(math.log(A[j][3] - A[j][1]) / math.log(SHAPE_BAND))
    return lab, feat, bandof


def _shape_nearest(lab: list, feat: dict, bandof: dict, said: dict) -> list:
    """`_shape_nearest_scan`'s pairs without comparing every pair (ALGORITHM.md): an exact nearest neighbour in a
    vantage-point tree over the page's distinct bitmaps, the distance being at least its Hamming part. A component is
    a finding when its nearest carries another character and none of its own character stands at that distance or
    nearer. An outside noisy scan of 3677 labelled components and 3527 distinct bitmaps: 3.0 s by the U^2 walk before,
    0.56 s here (scratch prototype, the same pairs on 8 outside pages)"""
    uniq = sorted({feat[j][0] for j in lab})
    uid = {u: i for i, u in enumerate(uniq)}
    table = _shape_table(lab, feat, bandof, said, uid)
    root = _vp_tree(uniq)
    reach = collections.Counter((frozenset(said[j]), bandof[j]) for j in lab)
    memo = {}

    def nearest(j, prefix, bound):
        bj, aj = feat[j]
        b, u = bandof[j], uid[bj]
        asps, ids = table[prefix + (b, u)]
        here = ids[bisect.bisect_left(asps, aj)]
        key = (prefix, b, u, aj, here.index(j) if j in here else 2, bound)   # j reaches the result only through here
        if key not in memo:
            memo[key] = _vp_nearest(root, uniq, table, j, bj, aj, b, prefix, bound)
        return memo[key]

    out = []
    for j in lab:
        own, b = frozenset(said[j]), bandof[j]
        if reach[(own, b - 1)] + reach[(own, b)] + reach[(own, b + 1)] < 2:
            continue                                 # a character set once in reach has no class to be nearer to
        best = nearest(j, (), math.inf)
        if said[best[1]] == said[j]:
            continue
        if nearest(j, (own,), best[0])[1] is None:   # no component of its own character at that distance or nearer
            out.append((j, best[1]))
    return out


#: the leaf size of the shape test's vantage-point tree (ALGORITHM.md); 4, 8 and 16 cost alike on 8 outside pages
SHAPE_LEAF = 8


def _shape_table(lab: list, feat: dict, bandof: dict, said: dict, uid: dict) -> dict:
    """(band, bitmap) and (character, band, bitmap) -> (distinct aspects ascending, the two lowest ids at each)"""
    groups = collections.defaultdict(list)
    for j in lab:
        b, u = bandof[j], uid[feat[j][0]]
        groups[(b, u)].append((feat[j][1], j))
        groups[(frozenset(said[j]), b, u)].append((feat[j][1], j))
    table = {}
    for key, ents in groups.items():
        ents.sort()
        asps, ids = [], []
        for a, j in ents:
            if asps and asps[-1] == a:
                if len(ids[-1]) < 2:
                    ids[-1].append(j)
            else:
                asps.append(a)
                ids.append([j])
        table[key] = (asps, ids)
    return table


def _vp_tree(uniq: list):
    """a vantage-point tree over the indices of `uniq` by Hamming distance: a leaf is a list of at most SHAPE_LEAF
    indices; a node is (vantage, inner lo, inner hi, outer lo, outer hi, inner, outer), the bounds being the least and
    greatest distance from the vantage point on each side (inner hi -1 when the inner side is empty)"""
    def build(ids):
        if len(ids) <= SHAPE_LEAF:
            return ids
        p = ids[0]
        ds = sorted((_ONES(uniq[p] ^ uniq[i]), i) for i in ids[1:])
        inner, outer = ds[:len(ds) // 2], ds[len(ds) // 2:]
        return (p, inner[0][0] if inner else 0, inner[-1][0] if inner else -1, outer[0][0], outer[-1][0],
                build([i for _, i in inner]), build([i for _, i in outer]))
    return build(list(range(len(uniq))))


def _vp_nearest(root, uniq: list, table: dict, j: int, bj: int, aj: float, b: int, prefix: tuple, bound: float):
    """the (distance, id) least over the components under `prefix` in bands b-1..b+1 other than j, at most `bound`
    away, or (inf, None): every bitmap whose Hamming distance is within the best found (and the bound) is visited"""
    best = [math.inf, None]

    def visit(h, v):
        if h > best[0] or h > bound:
            return
        for bb in (b - 1, b, b + 1):
            got = table.get(prefix + (bb, v))
            if got is None:
                continue
            asps, ids = got
            k = bisect.bisect_left(asps, aj)
            for t in (k - 1, k, k + 1):              # k + 1 only past j's own aspect when j alone stands there
                if not 0 <= t < len(asps) or (t == k + 1 and not (k < len(asps) and asps[k] == aj)):
                    continue
                o = next((i for i in ids[t] if i != j), None)
                if o is None:
                    continue
                d = h + 20 * abs(aj - asps[t])
                if d <= bound and (d, o) < (best[0], best[1] if best[1] is not None else math.inf):
                    best[0], best[1] = d, o

    stack = [root]
    while stack:
        node = stack.pop()
        if type(node) is list:
            for v in node:
                visit(_ONES(bj ^ uniq[v]), v)
            continue
        p, ilo, ihi, olo, ohi, inner, outer = node
        dq = _ONES(bj ^ uniq[p])
        visit(dq, p)
        tau = min(best[0], bound)                    # a side all farther than tau in Hamming alone holds nothing
        sides = [(outer, max(olo - dq, dq - ohi, 0) <= tau), (inner, ihi >= 0 and max(ilo - dq, dq - ihi, 0) <= tau)]
        if dq > (ihi + olo) / 2:
            sides.reverse()                          # the nearer side last, so it is searched first
        stack.extend(side for side, keep in sides if keep)
    return best[0], best[1]


def _shape_nearest_scan(lab: list, feat: dict, bandof: dict, said: dict) -> list:
    """the oracle of `_shape_nearest` (tests/test_judge.py): every labelled component against every candidate of its
    band and the two beside it"""
    band = collections.defaultdict(list)
    for j in lab:
        band[bandof[j]].append(j)
    out, groups = [], {}
    for j in lab:
        b = bandof[j]
        if b not in groups:                          # the candidates of a band: its own and the two beside it, once
            ids = [o for d in (-1, 0, 1) for o in band.get(b + d, ())]
            pos = collections.defaultdict(list)
            for p, o in enumerate(ids):
                pos[frozenset(said[o])].append(p)
            groups[b] = (ids, [feat[o][0] for o in ids], [feat[o][1] for o in ids], pos, {o: p for p, o in enumerate(ids)})
        ids, bits, asp, pos, at = groups[b]
        sj = said[j]
        own = [p for p in pos.get(frozenset(sj), ()) if ids[p] != j]
        if not own:                                  # a character set once on the page has no class to be nearer to
            continue
        bj, aj = feat[j]
        ds = [n + 20 * abs(aj - a) for n, a in zip(map(_ONES, map(bj.__xor__, bits)), asp)]
        ds[at[j]] = math.inf
        least = min(ds)
        best = (least, min(o for d, o in zip(ds, ids) if d == least))
        mine = min((ds[p], ids[p]) for p in own)
        if said[best[1]] != sj and best[0] < mine[0]:
            out.append((j, best[1]))
    return out


#: a same-topology substitution the residual counts (T-? BLIND, coordinator 2026-11-30): t and n, each tested against
#: the other. Planted swaps on the 7 scan pages (work/run-files/blind): t/n seen by the residual 3 of 50 before, by this
#: test 44 of 50, false 14 of 1,817 unplanted; l/1 was 41 of 49 but false 143 of 618 (CM's l and 1 are too close for
#: the scans' faces) and rn/m is seen already (38 of 41: rn adds a component), so neither is tested
SWAP_RIVAL = {"t": "n", "n": "t"}
#: the face guard: no swap finding on a page where neither t nor n fits CM (the median own-template distance of the
#: paired t's and of the paired n's both beyond this). lib:17bb8765932c p30's heavy Fraktur-like face: 12 of 12 flags
#: false, median fits 44.5 / 43.2; the six other scan pages 30.8 at most for the better-fitting letter
SWAP_FIT_MAX = 35.0
#: a swap finding needs the rival to fit better by this much (Hamming bits of 144 plus 20 x aspect). Planted t/n swaps
#: on 8 scan readings won by 26.2-80.2 (55 of 57 by more than 35); the test's own flags on the unplanted readings by
#: 0.2-32.2 but one (46.2): italic maths n, a heavy t, letters merged into one component, which CM's roman t and n fit
#: alike. Without it the 20 flags on the board's readings were all false, by eye (2026-11-30)
SWAP_MARGIN = 35.0
#: only a letter the snippet set upright roman is tested, the face of the templates: maths italic (CMMI) is another
#: letter shape, and an italic n over the scan's italic n fitted CM's roman t better (BH1 p113 Gemma4 L10, by eye)
SWAP_FACE = re.compile(r"(?:SFRM|ECRM|CMR|LMRoman\d+-Regular)")
PREFIX_RE = re.compile(r"^[A-Z]{6}\+")
_SWAP_T = {}


def _swap_templates(wd: str) -> dict:
    """t and n as the scan route sets them (10 pt, T1 CM, SNIP_DPI): (12x12 bitmap, aspect), once per process"""
    if _SWAP_T:
        return _SWAP_T
    from . import classify, pnmio
    from .raster import InkMask
    d = os.path.join(wd, "swap-templates")
    os.makedirs(d, exist_ok=True)
    # the folder goes as soon as the templates are read: two full-page PGMs at SNIP_DPI, ~35 MB each, were left in
    # every scan judge's work folder (board_run: 68 of them, 2.1 GB, in a six-page gate; glyphdrill3-66, 2026-12-02)
    try:
        with open(os.path.join(d, "t.tex"), "w") as fh:
            fh.write("\\documentclass[10pt]{article}\\usepackage[T1]{fontenc}\\pagestyle{empty}\\begin{document}"
                     "\\noindent t\\newpage\\noindent n\\end{document}\n")
        tool.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "t.tex"], cwd=d,
                       capture_output=True, check=True)
        for ch, p in zip("tn", render(os.path.join(d, "t.pdf"), os.path.join(d, "tp"), dpi=SNIP_DPI)):
            m = pnmio.load_mask(p, dpi=SNIP_DPI)
            x0, y0, x1, y1 = components(p, SNIP_DPI)[0][:4]
            rows = [m.data[y * m.width + x0: y * m.width + x1] for y in range(y0, y1)]
            _SWAP_T[ch] = (classify.normalise(InkMask(b"".join(rows), x1 - x0, y1 - y0)), (x1 - x0) / max(y1 - y0, 1))
    finally:
        shutil.rmtree(d, ignore_errors=True)
    return _SWAP_T


def swaps(A: list, said: dict, mask, wd: str, fonts: dict | None = None, feats: dict | None = None) -> tuple:
    """the page components the reading set as t or n whose rival's CM template fits better than their own by SWAP_MARGIN
    (12x12 normalise, Hamming plus 20 x the aspect difference, as `disagreements`). One pair, nothing else on the page:
    leaving a line out cannot lower another line's count. Returns ([(component, set, rival)], tested, page fit or
    None); no findings when the page fit is beyond SWAP_FIT_MAX"""
    T = _swap_templates(wd)
    feats = {} if feats is None else feats
    dist = {"t": [], "n": []}
    out = []
    for j, s in said.items():
        if len(s) != 1 or A[j][3] - A[j][1] < SHAPE_MIN:
            continue
        c = next(iter(s))
        if c not in SWAP_RIVAL or (fonts is not None and not all(SWAP_FACE.match(PREFIX_RE.sub("", f or ""))
                                                                 for f in fonts.get(j, {""}))):
            continue
        b, a = _shape_of(A, mask, j, feats)
        d = lambda k: bin(b ^ T[k][0]).count("1") + 20 * abs(a - T[k][1])
        own = d(c)
        dist[c].append(own)
        if own - d(SWAP_RIVAL[c]) >= SWAP_MARGIN:
            out.append((j, c, SWAP_RIVAL[c]))
    meds = [sorted(v)[len(v) // 2] for v in dist.values() if v]
    fit = min(meds) if meds else None
    tested = sum(len(v) for v in dist.values())
    return ([] if fit is None or fit > SWAP_FIT_MAX else out), tested, fit


#: the page's fit to CM, from its ink alone: this quantile of each letter-sized component's distance to the nearer of
#: CM's t and n (the swap test's 12 x 12 measure). The swap guard's fit is the reading's (its t and n), and two
#: readings of one page fell on both sides of SWAP_FIT_MAX (heldout lib:bd92b1f3ff42 p196: MathPix 24.2, ours 38.2),
#: so a residual term decided by it judged one page two ways. Measured on 34 scan pages (work/run-files/pagefit):
#: CM-like faces 8-33, lib:17bb8765932c p30's Antiqua 42, NQ62459's 42-44, typewriter and sans faces 40-67
PAGE_FIT_Q = 0.05


def page_fit(A: list, mask, wd: str, big: int, feats: dict | None = None) -> float | None:
    """the page's fit to CM's t and n (PAGE_FIT_Q of its letter-sized components' distances), None with none"""
    T = _swap_templates(wd)
    feats = {} if feats is None else feats
    ds = []
    for j, (x0, y0, x1, y1, _) in enumerate(A):
        if y1 - y0 < SHAPE_MIN or y1 - y0 > 1.5 * big:
            continue
        b, a = _shape_of(A, mask, j, feats)
        ds.append(min(bin(b ^ T[k][0]).count("1") + 20 * abs(a - T[k][1]) for k in ("t", "n")))
    ds.sort()
    return ds[int(PAGE_FIT_Q * len(ds))] if ds else None


#: a picture's texture, from the page's own grey ink and nothing a reader says (a reading's image regions would let
#: it hide ink by declaring them). Measured on two stippled drawings (heldout2 lib:df3bd169de3c p1), a magazine photo
#: (lib:554f13574fa5 p2) and two pages of printed halftone faces (lib:7a9534484e30 p9, p10), the last two outside the
#: sets, against 32 text-only scan pages (the 147 sets' and work/run-files/scanheld's; work/run-files/photo2):
#: - BLOCK: a third of an inch square;
#: - SPECK, SPECKS: the block's small components below SPECK of the letter height, at least SPECKS of them (a text
#:   block's i-dots and umlauts are a minority, and at 0.5 they took a caption's letters);
#: - MID: and its dark pixels (grey < 208) mostly mid tone (48..207): a scanned drawing's 60-99 %, body text's 23-56 %,
#:   a grey heading's 72-85 %, so the mid tone alone takes text; OR at least SCREEN specks: a printed halftone's dots
#:   are black (lib:7a9534484e30's photo blocks 7-60 % mid tone, 12-26 specks q10-q50), and a text page's
#:   speck-heavy blocks hold 8-13 (4 blocks on 14 pages);
#: - SEED: a picture starts at a block a component of figure size touches whose smaller side is at least SEED of the
#:   letter height (drawings and photos have pieces of 0.8 and more; table and footnote rules 0.1-0.3, which took a
#:   table's header letters on cam-cocuma87 p8), and grows through neighbouring blocks of that texture;
#: - BLACK, CORE: a letter-high component stays text when its share of near-black ink (grey < BLACK) is at least CORE
#:   of the page's own letters' median: letters 0.33-0.87 (q10 by page), photo ink 0-0.02, drawing strokes 0.02-0.39
#:   (q10-q90). It keeps a caption under a photo (lib:554f13574fa5 p2, 48 letters) and line ends at a gutter shadow
#:   (lib:f1de15bdd0ec p6).
PIC_MID = 0.6
PIC_SPECK = 0.5
PIC_SPECKS = 0.7
PIC_SCREEN = 12
PIC_SEED = 0.5
PIC_BLACK = 48
PIC_CORE = 0.5
PIC_REF = 400
MID_TONE = bytes(1 if 48 <= v < 208 else 0 for v in range(256))
DARK_TONE = bytes(1 if v < 208 else 0 for v in range(256))


def pictures(img, A: list, text_like: list, big: int) -> set:
    """the text-like components that lie in a picture (see PIC_MID): stipple and dots of a drawing or photo, judged
    from the page's grey alone; a set of indices into A"""
    b = max(1, round(img.dpi[0] / 3))               # (x, y) dpi
    W, H, g = img.width, img.height, img.gray
    blocks = collections.defaultdict(list)
    for j in text_like:
        c = A[j]
        blocks[((c[0] + c[2]) // 2 // b, (c[1] + c[3]) // 2 // b)].append(j)
    textured = set()
    for (bx, by), js in blocks.items():
        seg = b"".join(g[y * W + bx * b: y * W + min(bx * b + b, W)] for y in range(by * b, min(by * b + b, H)))
        dark = sum(seg.translate(DARK_TONE))
        specks = sum(A[j][3] - A[j][1] < PIC_SPECK * big for j in js)
        if dark and specks >= PIC_SPECKS * len(js) and (sum(seg.translate(MID_TONE)) >= PIC_MID * dark
                                                     or specks >= PIC_SCREEN):
            textured.add((bx, by))
    tl = set(text_like)
    figs = [c for j, c in enumerate(A)              # a drawing or photo, not a rule: ink in two dimensions
            if j not in tl and min(c[2] - c[0], c[3] - c[1]) >= PIC_SEED * big]
    region = {q for q in textured if any(c[0] // b <= q[0] <= (c[2] - 1) // b and c[1] // b <= q[1] <= (c[3] - 1) // b
                                         for c in figs)}
    todo = list(region)
    while todo:
        bx, by = todo.pop()
        for q in ((bx + dx, by + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
            if q in textured and q not in region:
                region.add(q)
                todo.append(q)
    pic = {j for q in region for j in blocks[q]}
    # a letter in a picture's block stays text by its black core (PIC_CORE), against the page's own letters, so a
    # pale scan is not judged by a fixed grey
    tall = [j for j in text_like if A[j][3] - A[j][1] >= PIC_SPECK * big]
    ref = [j for j in tall if j not in pic]
    ref = ref[::max(1, len(ref) // PIC_REF)][:PIC_REF]
    if ref and pic:
        black = bytes(1 if v < PIC_BLACK else 0 for v in range(256))
        ink = bytes(1 if v < 128 else 0 for v in range(256))

        def core(c):
            rows = b"".join(g[y * W + c[0]: y * W + c[2]] for y in range(c[1], c[3]))
            n = sum(rows.translate(ink))
            return sum(rows.translate(black)) / n if n else 0.0
        cores = sorted(core(A[j]) for j in ref)
        cut = PIC_CORE * cores[len(cores) // 2]
        pic -= {j for j in pic if A[j][3] - A[j][1] >= PIC_SPECK * big and core(A[j]) >= cut}
    return pic


#: the images a scan judge renders into its work folder: read from disk while it runs, removed when it ends. A page
#: (DPI) and a snippet page per line (SNIP_DPI) stayed in every scan page folder of board_run's gates (board156,
#: 7 scan pages: scan-page-N and dozens of scan-snip-N per column; coordinator, 2026-12-02)
SCAN_IMAGES = ("scan-page-*.pgm", "scan-snip-*.pgm")


#: the characters a verbatim line sets by code: TeX's specials and its ligature starts (-- `` '' <<), the rest as
#: themselves in T1's typewriter, which has every ASCII code at its own place
VERBATIM_CODE = set("\\{}$&#^_%~-`'<>,!?")


def verbatim_tex(text: str) -> str:
    """a reading's line as written, set character by character in typewriter: a LaTeX source listing on the page,
    which as LaTeX fails to set and so cost its whole ink (held-out lib:bd92b1f3ff42 p196: 29 listing lines NOT_SET,
    1,543 of ours' 1,779 missing)"""
    out = []
    for ch in " ".join(text.split()):
        out.append("\\ " if ch == " " else "\\char%d{}" % ord(ch) if ch in VERBATIM_CODE else ch)
    return "{\\ttfamily\\fontencoding{T1}\\selectfont " + "".join(out) + "}"


def line_text(ln: dict) -> str:
    """a reading's line as the scan judge sets it: a code line that is its characters (`judge.code_markup`) as written,
    in typewriter (`verbatim_tex`; coordinator 2026-12-24: pdfreader's correct reading of a printed
    "\\cmidrule(r){1-1}..." was set as LaTeX and drew table rules, +0.041); any other line as the glyph route sets it,
    without faces (`unface`) and with its text bars (`bars`)"""
    from . import judge as J
    if ln.get("type") == "code" and not J.code_markup(ln.get("text", "")):
        return verbatim_tex(ln.get("text", ""))
    return bars(unface(J.line_tex(ln)))


#: a leader dot (contents pages: item ..... page number): a component at most LEADER_SIZE of the page's text height
#: across, near square (LEADER_ASPECT), one of at least LEADER_MIN on one baseline (bottoms within LEADER_BASE of it),
#: each under LEADER_GAP heights from the last, at an even pitch (spread under LEADER_PITCH of its mean). Open scan
#: pages lib:96385cf82e22 p11, lib:df63d1c02d06 p15, lib:240f90bd7bcc p4 (gd3's readings): 799 of 854, 2602 of
#: 2891, 1531 of 1608 missing components are leaders, which no reader writes (MathPix included); every one taken
#: on p11 and p15 looked at, none of p15's halftone header; bold leaders (9 px dots) stay out
LEADER_SIZE, LEADER_ASPECT, LEADER_MIN, LEADER_BASE, LEADER_GAP, LEADER_PITCH = 0.35, 2.5, 5, 0.15, 1.5, 0.2
#: the text height leaders are measured in: this percentile of the page's component heights
LEADER_HEIGHT = 0.9


def leaders(boxes: list, big: float) -> set:
    """the indices of the boxes (x0, y0, x1, y1, ...) that are leader dots (LEADER_*), in a page whose text height is `big`. Counted
    beside the residual, never taken out of it (coordinator 2026-12-24: missing stays as it is; `leaders` its own
    field, board_run shows missing - leaders)"""
    small = sorted((tuple(b[:4]) + (n,) for n, b in enumerate(boxes)
                    if max(b[2] - b[0], b[3] - b[1]) <= LEADER_SIZE * big
                    and 1 / LEADER_ASPECT <= (b[2] - b[0]) / max(1, b[3] - b[1]) <= LEADER_ASPECT),
                   key=lambda b: (b[3], b[0]))
    rows, row = [], []
    for b in small:                                  # one baseline: bottoms within LEADER_BASE of the row's first
        if row and b[3] - row[0][3] > LEADER_BASE * big:
            rows.append(row)
            row = []
        row.append(b)
    if row:
        rows.append(row)
    out = set()
    for row in rows:
        row.sort(key=lambda b: b[0])
        i = 0
        while i < len(row):
            j = i + 1
            while j < len(row) and row[j][0] - row[j - 1][2] < LEADER_GAP * big:
                j += 1
            seg = row[i:j]
            if len(seg) >= LEADER_MIN:
                pitch = [seg[k + 1][0] - seg[k][0] for k in range(len(seg) - 1)]
                mean = sum(pitch) / len(pitch)
                if mean > 0 and (sum((x - mean) ** 2 for x in pitch) / len(pitch)) ** 0.5 <= LEADER_PITCH * mean:
                    out.update(b[4] for b in seg)
            i = j
    return out


def line_cost(text_like: list, own: dict, missing: list, found) -> tuple:
    """the cap: each line costs at most what its absence would, the page ink it owns (each text-like component owned
    by the first line whose box holds it): (cost, lines capped, their components, [(line, its findings, its ink)]).
    Missing ink no line owns is paid in full, as is a line's finding where it owns no ink"""
    pop, owner = set(text_like), {}
    for i, js in own.items():
        for j in js:
            if j in pop:
                owner.setdefault(j, i)
    held = collections.Counter(owner.values())
    lost = collections.Counter(owner[j] for j in missing if j in owner)
    cost, capped, capped_comps, at_cap = len(missing) - sum(lost.values()), 0, 0, []
    for i in sorted(set(held) | set(found)):
        f = found[i] + lost[i]
        if held[i] and f >= held[i]:
            capped += 1
            capped_comps += held[i]
            at_cap.append((i, f, held[i]))
        cost += min(f, held[i]) if held[i] else f
    return cost, capped, capped_comps, at_cap


def judge_scan(a_pdf: str, pno: int, lines_json: str, wd: str, out=sys.stdout, snippet: str | None = None,
               compiler=None) -> dict:
    """`_judge_scan`, leaving no image in `wd` (SCAN_IMAGES), whether it returns or raises"""
    try:
        return _judge_scan(a_pdf, pno, lines_json, wd, out, snippet, compiler)
    finally:
        for pat in SCAN_IMAGES:
            for p in glob.glob(os.path.join(glob.escape(wd), pat)):
                os.remove(p)


def _page_side(a_pdf: str, pno: int, wd: str) -> tuple:
    """what the scan route takes from the page alone, whatever the reading (judge_batch shares it between a page's
    jobs, judge.memo): its ink components, its mask, their heights sorted, the letter height, the text-like
    components outside pictures, and the picture components. Nothing downstream changes them"""
    page_pgm = render(a_pdf, os.path.join(wd, "scan-page"), pno)[0]
    A = components(page_pgm)
    scan_mask = pnmio.load_mask(page_pgm, dpi=DPI)
    hs = sorted(c[3] - c[1] for c in A)
    # the population, from the page alone: every ink component up to text size, small print and specks included.
    # It was text-like heights (0.3-2.5 of the median) plus the ink under the reading's own lines, so it moved with
    # the reading: a line taken out took its small print out of the count, and leaving lines out paid
    # (lib:d8a2bb86b4e5 p2; the per-line cap below holds only over a population no reading can change)
    # its size bound from the upper half of the heights: on a contents page the leader dots outnumber the letters, the
    # median was a dot, and the letters themselves fell outside 2.5 of it (lib:d8a2bb86b4e5 p2)
    top = hs[len(hs) // 2:]
    big = top[len(top) // 2] if top else 1
    text_like = [j for j, c in enumerate(A) if c[3] - c[1] <= 2.5 * big and c[2] - c[0] <= 5 * big]
    img = pnmio.read_pnm(page_pgm, dpi=DPI)
    picture = pictures(img, A, text_like, big)
    A = ring_holes(img, A, text_like)
    return A, scan_mask, hs, big, [j for j in text_like if j not in picture], picture


#: the lighter cut a broken ring is closed at (ring_holes). At 175 dpi grey the thin diagonals of a Times o, e, a come
#: out at 140-190 in the 300 dpi render, above the cut at 128: the ring breaks, the counter leaks into the paper, and
#: a right letter was a HOLES finding (set6 p1-20, synth Times: 6,431 of 6,641 holes marks page 0 / rendered 1,
#: precision 40.2 %; real Times pages box-averaged to 175 dpi: 11-97 such marks per 1000 text-like components)
RING_CUT = 170
#: the margin, in px, a component may grow by at RING_CUT and still count as itself (beyond it, it may have joined a
#: neighbour, and its holes stand)
RING_PAD = 1


def _page_cut(a_pdf: str, pno: int, wd: str, cut: int) -> tuple:
    """(ink components, mask) of the page at one of cellshape.CUTS (once per page, judge.memo), from the page's image
    where this run rendered it (`_page_side`); a later job of a batch has that side from the memo and renders again"""
    here = glob.glob(os.path.join(glob.escape(wd), "scan-page-*.pgm"))
    mask = pnmio.load_mask(here[0] if here else render(a_pdf, os.path.join(wd, "scan-page"), pno)[0], dpi=DPI, threshold=cut)
    return [(x0, y0, x1 + 1, y1 + 1, holes) for x0, y0, x1, y1, area, holes in ink_components(mask) if area >= 4], mask


def ring_holes(img, A: list, idx: list) -> list:
    """A with the hole count of each component in idx raised to its count at RING_CUT, where the lighter cut joins it
    to nothing beyond RING_PAD px of its own box (ALGORITHM.md). A new list; holes never fall. A counter the scan
    FILLED has no hole at the lighter cut either and stays a HOLES finding (the module docstring's rule)"""
    W, H, g = img.width, img.height, img.gray
    lut = bytes(0xFF if v < RING_CUT else 0 for v in range(256))
    out, crop = list(A), RING_PAD + 1                  # one px past the margin, to see a component leave it
    for j in idx:
        x0, y0, x1, y1, holes = A[j]                   # half-open
        cx0, cy0, cx1, cy1 = max(0, x0 - crop), max(0, y0 - crop), min(W, x1 + crop), min(H, y1 + crop)
        w = cx1 - cx0
        data = b"".join(g[y * W + cx0: y * W + cx1] for y in range(cy0, cy1)).translate(lut)
        lab = ink_components(raster.InkMask(data, w, cy1 - cy0))
        lo_x, lo_y, hi_x, hi_y = x0 - cx0, y0 - cy0, x1 - 1 - cx0, y1 - 1 - cy0     # A's box in the crop, inclusive
        home = [c for c in lab if c[0] <= lo_x and c[1] <= lo_y and c[2] >= hi_x and c[3] >= hi_y]
        if not home:
            continue
        c = min(home, key=lambda c: (c[2] - c[0]) * (c[3] - c[1]))
        inside = (c[0] >= lo_x - RING_PAD and c[1] >= lo_y - RING_PAD and c[2] <= hi_x + RING_PAD
                  and c[3] <= hi_y + RING_PAD)
        if inside and c[5] > holes:
            out[j] = (x0, y0, x1, y1, c[5])
    return out


def _read_json(path: str):
    """a reading's lines.json, decoded; nothing in the scan route changes it (judge_batch shares it between the
    document's jobs and both of its passes)"""
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _set_alone(texts: list, sizes: list, pre: str, wd: str) -> tuple:
    """one page's lines in one pdflatex run of their own (a group of one, the fonts' page included), in `wd`"""
    from . import judge as J
    pdf, got = J.compile_group([(texts, sizes)], pre, wd)   # NEEDS
    return pdf, got[0][0], got[0][1], got[0][2]


def _judge_scan(a_pdf: str, pno: int, lines_json: str, wd: str, out=sys.stdout, snippet: str | None = None,
                compiler=None) -> dict:
    """snippet: the lines already set, page i + 1 for line i (a compiled reference's own ink, inkdrill/reference.py):
    nothing is compiled, and every line counts as set. compiler(texts, sizes, preamble, wd) -> (pdf, failed, dropped,
    first page): judge_batch's, which sets many jobs' lines in one pdflatex run (ALGORITHM.md); by default this page's
    lines alone. It is asked before any page work, so the batch's first pass, which only collects, renders no page"""
    from . import judge as J                         # the reading's lines and their setting are the glyph route's
    os.makedirs(wd, exist_ok=True)
    doc = J.memo(("scan-lines", os.path.abspath(lines_json), None), _read_json, lines_json)   # a book's: 0.5 s, read
    pg = next((p for p in doc["pages"] if p.get("page") == pno), None) or doc["pages"][pno - 1]   # once per batch
    lv = J.leaves(pg)
    texts = [line_text(ln) for ln in lv]
    failed, pages, bo, unset, snip = {}, [], 0, set(), ""
    if texts and snippet:
        snip = snippet
        if os.path.exists(snip):
            pages = render(snip, os.path.join(wd, "scan-snip"), dpi=SNIP_DPI)
    elif texts:
        snip, failed, dropped, bo = (compiler or _set_alone)(texts, [10.0] * len(texts), J.needs_preamble(doc), wd)
        unset = {i for i, t in enumerate(texts) if any(ch in t for ch in dropped)}
        if os.path.exists(snip):                     # G2: no document, no line. A group's PDF is rendered once
            pages = J.memo(("scan-snip", os.path.abspath(snip), None), render, snip,
                           os.path.join(os.path.dirname(snip), "scan-snip"), None, SNIP_DPI)
    pw_pt, _ = J.page_size(a_pdf, pno)
    k = pw_pt / pg["page_width"] * DPI / 72 if pg.get("page_width") else 0.0   # reading px -> 300 dpi px
    A, scan_mask, hs, big, text_like, picture = J.memo(("scan-page", a_pdf, pno), _page_side, a_pdf, pno, wd)
    # a line that failed as LaTeX is set again as written, in typewriter (`verbatim_tex`), and judged on its ink
    verbatim = {}
    redo = sorted(i for i in failed if i not in unset and lv[i].get("text", "").strip())
    if redo:
        vd = os.path.join(wd, "verbatim")
        os.makedirs(vd, exist_ok=True)
        vt = [verbatim_tex(lv[i]["text"]) for i in redo]
        vsnip, vgot = J.compile_group([(vt, [10.0] * len(vt))], "", vd)
        vfailed, _, vbo = vgot[0]
        vpages = render(vsnip, os.path.join(vd, "scan-snip"), dpi=SNIP_DPI) if os.path.exists(vsnip) else []
        for n, i in enumerate(redo):
            if n not in vfailed and vbo + n < len(vpages):
                verbatim[i] = vpages[vbo + n]
                del failed[i]
    covered, invented, holes, rendered, judged, not_set = set(), 0, 0, 0, 0, 0
    beyond = set()                                   # page ink under a line whose characters TeX cannot set
    unplaced = cells = 0
    todo = []                                        # (line, page ink under its box, rendered components, its page)
    own, found = {}, collections.Counter()           # line -> the page ink under its box; line -> its findings
    free = collections.Counter()                     # line -> its invented ink over paper or a picture (`over_paper`)
    pics = set(range(len(A))) - set(text_like)       # picture and figure ink: all ink but the text-like (`pictures`)
    said, said_line = {}, {}                         # page component -> the characters the reading set on it, its line
    said_font = {}                                   # page component -> the snippet fonts of those characters
    for i, ln in enumerate(lv):
        r = ln.get("region")
        if not isinstance(r, dict):                  # no geometry: not set here, its ink stays missing
            print(f"N L{i} UNPLACED", file=out)
            unplaced += 1
            continue
        box = (r["top_left_x"] * k, r["top_left_y"] * k, (r["top_left_x"] + r["width"]) * k,
               (r["top_left_y"] + r["height"]) * k)
        under_box = [j for j, c in enumerate(A)
                     if box[0] <= (c[0] + c[2]) / 2 < box[2] and box[1] <= (c[1] + c[3]) / 2 < box[3]]
        if i not in unset:
            own[i] = under_box
        if i in unset:                               # a script pdflatex drops (CJK): unmeasurable, not missing;
            print(f"N L{i} UNSETTABLE", file=out)    # it was missing, so a reading garbled into Latin scored better
            beyond.update(under_box)                 # (CN208060706U p3: 5 % of letters swapped, 0.386 -> 0.290)
            continue
        if i in verbatim:
            print(f"V L{i} VERBATIM", file=out)
        if i in failed or (i not in verbatim and bo + i >= len(pages)):   # why, on the line: one run lost every line once
            why = failed.get(i) or ("no snippet PDF: " + latex_error(wd) if not os.path.exists(snip) else "no snippet page")
            print(f"N L{i} NOT_SET {' '.join(str(why).split())[:120]}", file=out)   # under load, and said nothing
            not_set += 1
            continue
        if not under_box:
            continue
        B = components(verbatim[i] if i in verbatim else pages[bo + i], SNIP_DPI)
        if not B:
            continue
        judged += 1
        rendered += len(B)
        todo.append((i, under_box, B, verbatim[i] if i in verbatim else pages[bo + i]))
    # the line's map: the rendered line warped onto the page line (`line_warp`), each rendered component judged
    # where the warp puts it (`warped`). Word alignment by widths shifted every pair after a broken glyph by one
    # (ibm50 lib:1b9dcd7d2590 L26: the reading's \neq landed on the scan's broken 0, its arrow went unseen), and
    # one extent map drifted by a symbol along a display (coordinator 2026-12-26). A line far off the page's scale
    # (`page_scale`) is too long or too short, not drawn in another font
    scale = page_scale(A, todo)
    try:                                             # every judged line's snippet page in one mutool run
        boxes = char_boxes(snip, bo + min(t[0] for t in todo) + 1, bo + max(t[0] for t in todo) + 1) if todo else {}
    except Exception:
        boxes = {}
    at_cut = functools.cache(lambda cut: J.memo(("scan-cut", a_pdf, pno, cut), _page_cut, a_pdf, pno, wd, cut))
    for i, under_box, B, line_pgm in todo:
        glyphs = boxes[bo + i + 1] if bo + i + 1 in boxes else char_boxes(snip, bo + i + 1)
        snip_mask = pnmio.load_mask(line_pgm, dpi=SNIP_DPI)
        qs = []
        for ja, b in row_parts(texts[i], A, under_box, B, scale):
            warp = line_warp(A, ja, b, scan_mask, snip_mask, scale, lambda: at_cut(RING_CUT)[0],
                             lv[i].get("type") == "math")
            qs += [(c, warp(c)) for c in b]
        held = collections.Counter(j for _, q in qs for j in centred(A, under_box, q))
        sole = {j for j, n in held.items() if n == 1}
        main = main_bodies(glyphs, B)
        weighed = []
        if lv[i].get("type") == "math" and scale:    # the cell test (cellshape.py): a sign or letter for another
            edge = [min(A[j][0] for j in under_box) - 9, min(A[j][1] for j in under_box) - 9,
                    max(A[j][2] for j in under_box) + 9, max(A[j][3] for j in under_box) + 9]
            cuts = [([a for a in cs if edge[0] <= (a[0] + a[2]) / 2 <= edge[2] and edge[1] <= (a[1] + a[3]) / 2 <= edge[3]], m)
                    for cs, m in map(at_cut, cellshape.CUTS)]
            weighed = cellshape.weigh(cuts, glyphs, qs, snip_mask, scale, _normalise_box)
        fitting = cellshape.fits(weighed)
        # whose ink is another character's: no lighter cut excuses it (a minus set on a printed = found one of its bars there)
        foreign = {id(c) for w in weighed if w[4] - w[5] >= cellshape.MARGIN for c in w[3]}
        charged = set()                              # its rendered components with a finding of their own
        for bs, js in [(B, under_box)]:
            mapped = [(c, warped(A, js, c, q, sole)) for c, q in qs]
            claimed = {x for _, (kind, _, j) in mapped if kind != "invented" for x in j}
            holder = collections.defaultdict(set)    # a page component -> the rendered ones that stand on it
            for c, (kind, _, j) in mapped:
                for x in j if kind != "invented" else ():
                    holder[x].add(id(c))
            if weighed:
                extra = superfluous(A, js, mapped, glyphs, scale, at_cut(RING_CUT)[0])
                mapped = [(c, ("invented", m[1], []) if id(c) in extra else m) for c, m in mapped]
            else:
                extra = ()
            taken = set()                            # the lighter components already given to one
            for c, (kind, q, j) in mapped:
                if kind != "invented" and len(j) == 1 and id(c) in main:
                    ch = char_of(glyphs, c)
                    if ch:
                        said.setdefault(j[0], set()).add(ch)
                        said_line.setdefault(j[0], i)
                        said_font.setdefault(j[0], set()).add(char_of(glyphs, c, 5))
                if kind != "ok" and id(c) in fitting and id(c) not in extra:    # its ink is there (cellshape.fits), and no other character's
                    at = fitting[id(c)]
                    ink = j if kind == "holes" else [x for x in js if at[0] <= (A[x][0] + A[x][2]) / 2 <= at[2]
                                                     and at[1] <= (A[x][1] + A[x][3]) / 2 <= at[3]]
                    if ink and (kind == "holes" or not claimed.intersection(ink)):
                        covered.update(ink)
                        claimed.update(ink)
                        continue
                if kind != "ok" and scale and id(c) not in foreign and id(c) not in extra:
                    at = dict(qs)[c] if kind == "holes" else q
                    for a in (a for cut in PALE_CUTS for a in pale_ink(c, at, at_cut(cut)[0], scale, kind == "holes")):
                        ink = [x for x in js if a[0] <= (A[x][0] + A[x][2]) / 2 <= a[2]
                               and a[1] <= (A[x][1] + A[x][3]) / 2 <= a[3]]
                        mid = ((a[0] + a[2]) // 2, (a[1] + a[3]) // 2)
                        if (not any(holder[x] - {id(c)} for x in ink)
                                and not any(abs(mid[0] - m[0]) + abs(mid[1] - m[1]) < 4 for m in taken)):
                            taken.add(mid)
                            covered.update(ink)
                            for x in ink:
                                holder[x].add(id(c))
                            kind = "ok"
                            break
                    if kind == "ok":
                        covered.update(j)
                        continue
                if kind != "ok":
                    charged.add(id(c))
                if kind == "invented":
                    invented += 1
                    if over_paper(A, q, pics):
                        free[i] += 1                 # over paper or a picture: outside the line's cap
                    else:
                        found[i] += 1
                    print(f"S L{i} invented {round(q[0])} {round(q[1])} {round(q[2])} {round(q[3])}", file=out)
                    continue
                covered.update(j)
                if kind == "holes":
                    holes += 1
                    found[i] += 1
                    print(f"S L{i} holes {A[j[0]][4]} {q} {A[j[0]][0]} {A[j[0]][1]}", file=out)
        if weighed:
            for char, other, at, parts in cellshape.findings(weighed):
                if not any(id(c) in charged for c in parts):   # a character costs once
                    cells += 1
                    found[i] += 1
                    print(f"S L{i} cell {char} {other} {at[0]} {at[1]}", file=out)
    feats = J.memo(("scan-feat", a_pdf, pno), dict)   # each component's 12 x 12 once per page (ALGORITHM.md)
    swapped, swap_tested, swap_fit = swaps(A, said, scan_mask, wd, said_font, feats) if said else ([], 0, None)
    for j, c, rival in swapped:                      # a t/n substitution: its line's finding, under the line's cap
        found[said_line[j]] += 1
        print(f"S L{said_line[j]} swap {c} {rival} {A[j][0]} {A[j][1]}", file=out)
    if swap_fit is not None and swap_fit > SWAP_FIT_MAX:
        print("N SWAP_GUARD fit %.1f > %.1f: the face fits CM for neither t nor n" % (swap_fit, SWAP_FIT_MAX), file=out)
    text_like = sorted(set(text_like) - beyond)
    missing = [j for j in text_like if j not in covered]
    mostly_unset = len(beyond) > len(text_like)       # more ink TeX cannot set than ink it can: not measured
    for j in missing:
        print(f"S missing {A[j][0]} {A[j][1]} {A[j][2]} {A[j][3]}", file=out)
    n = len(text_like)
    # the cap: a line costs at most what its absence would, the page ink it owns (each component owned by the first
    # line whose box holds it). A correct line the instrument maps badly cost more than leaving it out, so omission
    # paid (alex1 p21: MathPix's correct "(9.16), (9.22), (9.24) and (9.26)" line, 29 findings). A line at the cap
    # is one the instrument cannot tell from its absence: it is counted and named (`capped`), never hidden
    # shape: a page component whose nearest like-sized neighbour the reading calls another character, the BLIND
    # indicator (the route is blind to substitutions of one topology: fe56 p56's caption, ours' 1/l/t/z for the
    # scan's broken italic i cost nothing, MathPix's correct dotted i cost its dot)
    # it is reported beside the residual, never in it nor under the cap: a line's shape disagreements depend on the
    # OTHER lines' labels, so removing a line could lower them (coordinator, 2026-11-28: its own field). It counts the
    # consistency of a reading with the page's own shapes, not an error rate
    shape_pairs, shape_labelled = disagreements(A, said, scan_mask, feats)
    shape = len(shape_pairs)
    for j, other in shape_pairs:
        print(f"S L{said_line[j]} shape {next(iter(said[j]))} {next(iter(said[other]))} {A[j][0]} {A[j][1]}", file=out)
    cost, capped, capped_comps, at_cap = line_cost(text_like, own, missing, found)
    for i, f, h in at_cap:
        print(f"N L{i} CAPPED {f} {h}", file=out)
    cost += sum(free.values())                       # never under a cap
    res = dict(comps=n, missing=len(missing), invented=invented, holes=holes, rendered=rendered, lines=len(lv),
               lines_judged=judged, picture=len(picture), not_set=not_set, unplaced=unplaced, unsettable=len(unset), capped=capped, shape=shape,
               shape_labelled=shape_labelled,
               capped_comps=capped_comps, cells=cells, swaps=len(swapped), swap_tested=swap_tested, invented_paper=sum(free.values()),
               swap_fit="NA" if swap_fit is None else "%.1f" % swap_fit)
    # leaders are the page's, found among all its components (a run the reading partly covered stays whole), at
    # the page's 90th height percentile: on a contents page the dots outnumber the letters and `big` drifts toward
    # them (open lib:df63d1c02d06 p15: big 17 px, p90 24 px; 1,997 against 2,602 missing leader dots)
    lead = leaders(A, hs[int(LEADER_HEIGHT * len(hs))] if hs else 1)
    res["leaders"] = sum(1 for j in missing if j in lead)   # of `missing`, which keeps them
    # where the face fits CM for neither t nor n (page_fit), the residual cannot see a wrong letter: the
    # page's holes and extents are the setting's, alike for every reading (board lib:17bb8765932c p30, an 1880s
    # Antiqua: ~630 holes findings in every column; two garbage readings scored below a readable one). There the
    # page's own shapes judge the labels: the share of labelled components whose like-sized neighbour of the same
    # shape the reading calls another character (coordinator, 2026-12-01, B; 2026-11-28 kept it out elsewhere)
    # decided by the page, not the reading (page_fit): every reading of a page is judged alike
    pfit = J.memo(("scan-fit", a_pdf, pno), page_fit, A, scan_mask, wd, big, feats)   # the page's alone, as its side
    blind = pfit is not None and pfit > SWAP_FIT_MAX
    shape_rate = shape / shape_labelled if blind and shape_labelled else 0.0
    res["shape_rate"] = "%.6f" % shape_rate if blind else "NA"
    res["page_fit"] = "NA" if pfit is None else "%.1f" % pfit
    if blind:
        print("N SHAPE_IN_RESIDUAL %.6f: the face fits CM for neither t nor n" % shape_rate, file=out)
    print(f"# page {pno}: scan route, {len(lv)} lines, {len(A)} ink components, {n} text-like", file=out)
    print("SCAN1 " + " ".join(f"{k} {v}" for k, v in sorted(res.items())) +
          (" residual %.6f" % (cost / n + shape_rate) if n and judged and not mostly_unset
           else " residual NOT_RUN"),
          file=out)
    print(BLIND, file=out)                           # G3
    # a page whose every line TeX cannot set (CN208060706U p3: 37 of 39 lines Chinese) is not measured at all
    print("STATUS OK" if n and judged and not mostly_unset else "STATUS UNSETTABLE" if unset else "STATUS NO_INK",
          file=out)
    return res
