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
- A COUNTER THE SCAN FILLED (page holes < the setting's) stays a HOLES finding: at classify's 12 x 12 a page c and
  an e with its eye filled are one blob, so excusing it against CM's outline, against the page's own letters as the
  judged reading labels them, or as the other readings label them, also excused a reading that set every c as e
  (lib:025faeafae2f p153, BH1-9add65ca p113: its cost fell to 0 or below).
"""
from __future__ import annotations

import collections
import glob
import json
import math
import os
import re
import statistics
import shutil
import sys

from . import nest, pnmio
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


def components(pgm: str, dpi: int = DPI) -> list:
    """a rendered page's ink components: (x0, y0, x1, y1, holes), half-open, at least 4 px at 300 dpi"""
    # the ink half of nest() only: a hole COUNT is the component's cycle rank, and the background sweep that places
    # the holes cost a third of a scan page (board 191, 7 scan pages: components 4.3-12.6 s of 12-51 s)
    ink = nest.ink_only(pnmio.load_mask(pgm, dpi=dpi))
    least = 4 * (dpi / 300) ** 2                  # 4 px at 300 dpi, whatever the resolution
    return [(r.x0, r.y0, r.x1 + 1, r.y1 + 1, holes) for r, holes in ink.pairs() if r.area >= least]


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


#: the alignment's costs: a pair of words differs by |ln| of their width ratio; joining two words on one side (the gap
#: rule merged or split them) adds JOIN; a word left without a partner costs SKIP (a width ratio of e, 2.7)
JOIN = 0.3
PAGE_JOIN = 12
SKIP = 1.0


def align(wb: list, wa: list, A: list) -> tuple:
    """the line's rendered words wb (component lists) aligned with its page words wa (index lists into A) by their
    widths, in order: a dynamic programme over pairings 1:1, 2:1 and 1:n (n <= PAGE_JOIN) and words left alone -- the cheap form of
    Document Image Decoding's Viterbi alignment of a transcription with the image. Returns the aligned groups as
    (rendered components, page indices) and the rendered components of words left alone (invented); a page word left
    alone stays missing.

    A line whose word counts differed was mapped whole by extent, and the map drifted along it: a correct reading of a
    hard line cost more than leaving it out (alex1 p21: MathPix's correct "(9.16), (9.22), (9.24) and (9.26)" line, 29
    findings, where a reading without it paid its missing ink only)."""
    if not wb or not wa:
        return [], [c for w in wb for c in w]
    ext = lambda cs: (min(c[0] for c in cs), min(c[1] for c in cs), max(c[2] for c in cs), max(c[3] for c in cs))
    pb = [ext(w) for w in wb]
    pa = [ext([A[j] for j in w]) for w in wa]
    # rendered widths in page units by the two lines' extents, not their heights (a face wider than CM, or a box with
    # another share of ascenders, made every pair look unequal) nor their summed word widths (gaps left out: a page
    # word cut into letters has far less of it than its extent)
    s = (max(e[2] for e in pa) - min(e[0] for e in pa)) / max(max(e[2] for e in pb) - min(e[0] for e in pb), 1)
    wid_b = lambda i, n: max((pb[i + n - 1][2] - pb[i][0]) * s, 1.0)
    wid_a = lambda j, n: max(pa[j + n - 1][2] - pa[j][0], 1.0)
    nb, na = len(wb), len(wa)
    mw = max(sorted(wid_b(i, 1) for i in range(nb))[nb // 2], 1.0)   # the line's median rendered word, page units
    INF = float("inf")
    cost = [[INF] * (na + 1) for _ in range(nb + 1)]
    back = [[None] * (na + 1) for _ in range(nb + 1)]
    cost[0][0] = 0.0
    for i in range(nb + 1):
        for j in range(na + 1):
            c0 = cost[i][j]
            if c0 == INF:
                continue
            # every cost in one unit, width in median-word widths: a word left alone costs its own width, a pairing the
            # difference of its two widths. Absorbing a dropped word into a neighbour so costs at least that word's ink,
            # as leaving it alone does; per piece, a word cut into letters cost one SKIP per letter and was absorbed
            # instead (lib:cf33914ffd33 p6, lib:d8a2bb86b4e5 p2: a reading with words dropped scored better)
            steps = []
            if j < na:
                steps.append((0, 1, SKIP * wid_a(j, 1) / mw))
            if i < nb:
                steps.append((1, 0, SKIP * wid_b(i, 1) / mw))
            # a rendered word may take up to PAGE_JOIN page words: a scan whose letters stand apart is cut into far more
            # "words" than its reading has (cam-cocuma87 p8 L6: 60 page words against 13), and with 1:2 at most half
            # its ink stayed in no group, missing
            for di, dj in [(1, 1), (2, 1)] + [(1, n) for n in range(2, PAGE_JOIN + 1)]:
                if i + di <= nb and j + dj <= na:
                    steps.append((di, dj, abs(wid_b(i, di) - wid_a(j, dj)) / mw + (JOIN if di + dj > 2 else 0)))
            for di, dj, c in steps:
                if i + di <= nb and j + dj <= na and c0 + c < cost[i + di][j + dj]:
                    cost[i + di][j + dj] = c0 + c
                    back[i + di][j + dj] = (di, dj)
    spans, lone, i, j = [], [], nb, na
    while i or j:
        di, dj = back[i][j]
        i, j = i - di, j - dj
        if di and dj:
            spans.append(([c for w in wb[i:i + di] for c in w], [x for w in wa[j:j + dj] for x in w]))
        elif di:
            lone += wb[i]
    return spans[::-1], lone


#: a word whose x scale (page width / rendered width) is within this many letters of its line's median is as wide as
#: its rendering: no letter inserted or deleted (`fits`)
FIT_LETTERS = 0.5


def x_scale(A: list, js: list, bs: list) -> float:
    """a word's page width over its rendered width"""
    return (max(A[j][2] for j in js) - min(A[j][0] for j in js)) / max(max(c[2] for c in bs) - min(c[0] for c in bs), 1)


def fits(A: list, js: list, bs: list, median: float) -> bool:
    """the word is as wide as its rendering, to within FIT_LETTERS of a letter, against its line's median x scale: a
    letter inserted or deleted makes it 1/n too wide or too narrow"""
    return abs(x_scale(A, js, bs) / median - 1) <= FIT_LETTERS / max(len(bs), 1)


def latex_error(wd: str) -> str:
    """pdflatex's first error in the job's lines.log, or why there is none to read: a run that left no PDF and named
    no line (a write that failed, a run that was killed) says so on its NOT_SET lines"""
    try:
        with open(os.path.join(wd, "lines.log"), encoding="utf-8", errors="replace") as fh:
            return next((ln.strip() for ln in fh if ln.startswith("!")), "no error in lines.log")
    except OSError:
        return "no lines.log"


def mapped(A: list, js: list, bs: list, overlap: bool = False):
    """the rendered components bs mapped onto the page components A[js], each as ("invented", box, []) with no page ink
    under it, ("holes", its holes, [j]) over one page component whose hole count differs, or ("ok", box, under).
    As many on each side: the k-th with the k-th in x order. A map by extent drifted by part of a letter across a word
    in a face wider than CM's, and a page e paired with a rendered h (holes 1 / 0, then 0 / 1 beside it: alex1 p21's
    MathPix 0.179 -> 0.070). Otherwise by extent, x and y scaled separately.

    `overlap` (a word that `fits`): a box with no page component's centre in it is still on ink when it meets a page
    component's box. A degraded scan merges letters into one blob with one centre, and every correct letter on the
    blob but one was invented (heldout2 NQ62459 p54: the OCR layer's right text 0.2507, invented 245, against a
    garble built from the blobs, 0.1303). Only where the word fits, because a letter inserted into a word lands on
    ink as well (13 scan reading-pages, 240 planted insertions: seen 86 % by centres, 54 % by any overlap)"""
    if len(js) == len(bs) > 1:
        for c, j in zip(sorted(bs, key=lambda c: c[0]), sorted(js, key=lambda j: A[j][0])):
            yield ("holes", c[4], [j]) if A[j][4] != c[4] else ("ok", (A[j][0], A[j][1], A[j][2], A[j][3]), [j])
        return
    ax0, ay0 = min(A[j][0] for j in js), min(A[j][1] for j in js)
    ax1, ay1 = max(A[j][2] for j in js), max(A[j][3] for j in js)
    bx0, by0 = min(c[0] for c in bs), min(c[1] for c in bs)
    bx1, by1 = max(c[2] for c in bs), max(c[3] for c in bs)
    sx, sy = (ax1 - ax0) / max(bx1 - bx0, 1), (ay1 - ay0) / max(by1 - by0, 1)
    for c in bs:
        q = (ax0 + (c[0] - bx0) * sx - 2, ay0 + (c[1] - by0) * sy - 2, ax0 + (c[2] - bx0) * sx + 2,
             ay0 + (c[3] - by0) * sy + 2)
        under = [j for j in js if q[0] <= (A[j][0] + A[j][2]) / 2 < q[2] and q[1] <= (A[j][1] + A[j][3]) / 2 < q[3]]
        if not under and overlap:
            under = [j for j in js if q[0] < A[j][2] and A[j][0] < q[2] and q[1] < A[j][3] and A[j][1] < q[3]]
            if under:
                yield "ok", q, under
                continue
        if not under:
            yield "invented", q, []
        elif len(under) == 1 and A[under[0]][4] != c[4]:
            yield "holes", c[4], under
        else:
            yield "ok", q, under


def placed(A: list, js: list, bs: list, c: tuple) -> tuple:
    """the box on the page a rendered component c of the line's components bs lands in by the line's map onto its page
    components A[js], by extent with x and y scaled separately (as `mapped` places a line it maps whole)"""
    if not js or not bs:
        return (c[0], c[1], c[2], c[3])
    ax0, ay0 = min(A[j][0] for j in js), min(A[j][1] for j in js)
    ax1, ay1 = max(A[j][2] for j in js), max(A[j][3] for j in js)
    bx0, by0 = min(b[0] for b in bs), min(b[1] for b in bs)
    bx1, by1 = max(b[2] for b in bs), max(b[3] for b in bs)
    sx, sy = (ax1 - ax0) / max(bx1 - bx0, 1), (ay1 - ay0) / max(by1 - by0, 1)
    return (ax0 + (c[0] - bx0) * sx - 2, ay0 + (c[1] - by0) * sy - 2, ax0 + (c[2] - bx0) * sx + 2,
            ay0 + (c[3] - by0) * sy + 2)


def over_paper(A: list, q: tuple, picture: set) -> bool:
    """an invented component's box q on the page meets no page ink, or only picture ink (`picture`: the indices of A
    that are no text-like ink, a picture's stipple and figure ink): ink drawn over paper or over a
    picture, which no map of a correct line puts there (`judge_scan`'s cap leaves it out; coordinator 2026-12-25,
    amending 2026-11-28: the German inspection page lib:5c28dbfedd09 p207, a 491-character junk line over its edge
    strip, 115 findings charged 3)"""
    return all(j in picture for j, a in enumerate(A) if q[0] < a[2] and a[0] < q[2] and q[1] < a[3] and a[1] < q[3])


#: a page component smaller than this (px at 300 dpi) carries no shape worth a label (dots, specks)
SHAPE_MIN = 6
#: like-sized: heights within this ratio are compared (the nearest neighbour is looked for among them only)
SHAPE_BAND = 1.25


def char_boxes(pdf: str, page: int) -> list:
    """the characters of one snippet page with their boxes in SNIP_DPI px and their font: [(char, x0, y0, x1, y1, font)]"""
    if not pdf or not os.path.exists(pdf):
        return []
    from . import judge as J
    k = SNIP_DPI / 72
    return [(c[0], c[3] * k, c[4] * k, c[5] * k, c[6] * k, c[7]) for c in J.chars(pdf, page, page)[0]]


def char_of(glyphs: list, c, field: int = 0) -> str | None:
    """the character a rendered component belongs to (field 5: its font): the smallest glyph box holding its centre
    (+1 px)"""
    cx, cy = (c[0] + c[2]) / 2, (c[1] + c[3]) / 2
    hit = [g for g in glyphs if g[1] - 1 <= cx <= g[3] + 1 and g[2] - 1 <= cy <= g[4] + 1]
    return min(hit, key=lambda g: (g[3] - g[1]) * (g[4] - g[2]))[field] if hit else None


#: the set bits of an int: int.bit_count where there is one (3.10), else bin's
_ONES = getattr(int, "bit_count", None) or (lambda x: bin(x).count("1"))


def disagreements(A: list, said: dict, mask) -> list:
    """the page components whose reading contradicts the page's own shapes: of the components the reading set exactly
    one character on (SHAPE_MIN px and up), each one's nearest like-sized neighbour -- 12 x 12 bitmaps (classify's
    normalise), Hamming distance plus 20 x the aspect difference -- carries another character, strictly nearer than its
    own character's nearest; a character set once on the page is not judged (it has no class of its own). Returns
    ([(component, its nearest neighbour)], the number of labelled components compared) Leave-one-out 1-NN
    over the page's own labelled shapes: Document Image Decoding's templates from the image itself, in their
    cheapest form."""
    from . import classify
    from .raster import InkMask
    lab = [j for j, s in said.items() if len(s) == 1 and A[j][3] - A[j][1] >= SHAPE_MIN]
    feat, band = {}, collections.defaultdict(list)
    for j in lab:
        x0, y0, x1, y1 = A[j][:4]
        rows = [mask.data[y * mask.width + x0: y * mask.width + x1] for y in range(y0, y1)]
        feat[j] = (classify.normalise(InkMask(b"".join(rows), x1 - x0, y1 - y0)), (x1 - x0) / max(y1 - y0, 1))
        band[int(math.log(y1 - y0) / math.log(SHAPE_BAND))].append(j)
    out, groups = [], {}
    for j in lab:
        b = int(math.log(A[j][3] - A[j][1]) / math.log(SHAPE_BAND))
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
        # every candidate's distance in one pass at C speed; j itself (in its own band) is left out by an infinite
        # distance. The value is the same expression as before, so ties fall to the lower component id as the
        # (distance, component) tuples did
        ds = [n + 20 * abs(aj - a) for n, a in zip(map(_ONES, map(bj.__xor__, bits)), asp)]
        ds[at[j]] = math.inf
        least = min(ds)
        best = (least, min(o for d, o in zip(ds, ids) if d == least))
        mine = min((ds[p], ids[p]) for p in own)
        if said[best[1]] != sj and best[0] < mine[0]:
            out.append((j, best[1]))
    return out, len(lab)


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


def swaps(A: list, said: dict, mask, wd: str, fonts: dict | None = None) -> tuple:
    """the page components the reading set as t or n whose rival's CM template fits better than their own by SWAP_MARGIN
    (12x12 normalise, Hamming plus 20 x the aspect difference, as `disagreements`). One pair, nothing else on the page:
    leaving a line out cannot lower another line's count. Returns ([(component, set, rival)], tested, page fit or
    None); no findings when the page fit is beyond SWAP_FIT_MAX"""
    from . import classify
    from .raster import InkMask
    T = _swap_templates(wd)
    dist = {"t": [], "n": []}
    out = []
    for j, s in said.items():
        if len(s) != 1 or A[j][3] - A[j][1] < SHAPE_MIN:
            continue
        c = next(iter(s))
        if c not in SWAP_RIVAL or (fonts is not None and not all(SWAP_FACE.match(PREFIX_RE.sub("", f or ""))
                                                                 for f in fonts.get(j, {""}))):
            continue
        x0, y0, x1, y1 = A[j][:4]
        rows = [mask.data[y * mask.width + x0: y * mask.width + x1] for y in range(y0, y1)]
        b, a = classify.normalise(InkMask(b"".join(rows), x1 - x0, y1 - y0)), (x1 - x0) / max(y1 - y0, 1)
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


def page_fit(A: list, mask, wd: str, big: int) -> float | None:
    """the page's fit to CM's t and n (PAGE_FIT_Q of its letter-sized components' distances), None with none"""
    from . import classify
    from .raster import InkMask
    T = _swap_templates(wd)
    ds = []
    for x0, y0, x1, y1, _ in A:
        if y1 - y0 < SHAPE_MIN or y1 - y0 > 1.5 * big:
            continue
        rows = [mask.data[y * mask.width + x0: y * mask.width + x1] for y in range(y0, y1)]
        b, a = classify.normalise(InkMask(b"".join(rows), x1 - x0, y1 - y0)), (x1 - x0) / max(y1 - y0, 1)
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


def judge_scan(a_pdf: str, pno: int, lines_json: str, wd: str, out=sys.stdout, snippet: str | None = None) -> dict:
    """`_judge_scan`, leaving no image in `wd` (SCAN_IMAGES), whether it returns or raises"""
    try:
        return _judge_scan(a_pdf, pno, lines_json, wd, out, snippet)
    finally:
        for pat in SCAN_IMAGES:
            for p in glob.glob(os.path.join(glob.escape(wd), pat)):
                os.remove(p)


def _judge_scan(a_pdf: str, pno: int, lines_json: str, wd: str, out=sys.stdout, snippet: str | None = None) -> dict:
    """snippet: the lines already set, page i + 1 for line i (a compiled reference's own ink, inkdrill/reference.py):
    nothing is compiled, and every line counts as set"""
    from . import judge as J                         # the reading's lines and their setting are the glyph route's
    os.makedirs(wd, exist_ok=True)
    with open(lines_json, encoding="utf-8") as fh:
        doc = json.load(fh)
    pg = next((p for p in doc["pages"] if p.get("page") == pno), None) or doc["pages"][pno - 1]
    lv = J.leaves(pg)
    pw_pt, _ = J.page_size(a_pdf, pno)
    k = pw_pt / pg["page_width"] * DPI / 72 if pg.get("page_width") else 0.0   # reading px -> 300 dpi px
    page_pgm = render(a_pdf, os.path.join(wd, "scan-page"), pno)[0]
    A = components(page_pgm)
    scan_mask = pnmio.load_mask(page_pgm, dpi=DPI)
    hs = sorted(c[3] - c[1] for c in A)
    med = hs[len(hs) // 2] if hs else 1
    # the population, from the page alone: every ink component up to text size, small print and specks included.
    # It was text-like heights (0.3-2.5 of the median) plus the ink under the reading's own lines, so it moved with
    # the reading: a line taken out took its small print out of the count, and leaving lines out paid
    # (lib:d8a2bb86b4e5 p2; the per-line cap below holds only over a population no reading can change)
    # its size bound from the upper half of the heights: on a contents page the leader dots outnumber the letters, the
    # median was a dot, and the letters themselves fell outside 2.5 of it (lib:d8a2bb86b4e5 p2)
    top = hs[len(hs) // 2:]
    big = top[len(top) // 2] if top else 1
    text_like = [j for j, c in enumerate(A) if c[3] - c[1] <= 2.5 * big and c[2] - c[0] <= 5 * big]
    picture = pictures(pnmio.read_pnm(page_pgm, dpi=DPI), A, text_like, big)
    text_like = [j for j in text_like if j not in picture]
    texts = [line_text(ln) for ln in lv]
    failed, pages, bo, unset, snip = {}, [], 0, set(), ""
    if texts and snippet:
        snip = snippet
        if os.path.exists(snip):
            pages = render(snip, os.path.join(wd, "scan-snip"), dpi=SNIP_DPI)
    elif texts:
        snip, got = J.compile_group([(texts, [10.0] * len(texts))], J.needs_preamble(doc), wd)   # NEEDS
        failed, dropped, bo = got[0]
        unset = {i for i, t in enumerate(texts) if any(ch in t for ch in dropped)}
        if os.path.exists(snip):                     # G2: no document, no line
            pages = render(snip, os.path.join(wd, "scan-snip"), dpi=SNIP_DPI)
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
    unplaced = 0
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
        # word by word where the line's rendered words and the page's words under its box are as many; the whole
        # line otherwise. One map for the line let 10 pt CM's widths drift against the scan's along it: a correct
        # word's components landed between the page's (board 114 US6100897A p18, MathPix: invented 539 -> 310)
        wb = words(B)
        wa = words([A[j] + (j,) for j in under_box])
        spans, lone = align(wb, [[c[5] for c in w] for w in wa], A)
        for c in lone:                               # a rendered word the alignment gave no page word: invented
            invented += 1
            q = placed(A, under_box, B, c)           # on the page: snippet pixels drew it at the page's corner
            if over_paper(A, q, pics):               # (coordinator 2026-12-25, ibm50 lib:1b9dcd7d2590 L26)
                free[i] += 1                         # over paper or a picture: outside the line's cap
            else:
                found[i] += 1
            print(f"S L{i} invented-word {round(q[0])} {round(q[1])} {round(q[2])} {round(q[3])}", file=out)
        glyphs = char_boxes(snip, bo + i + 1)
        scales = [x_scale(A, js, bs) for bs, js in spans if js and bs]
        median = statistics.median(scales) if scales else 1.0
        for bs, js in spans:
            order = sorted(bs, key=lambda c: c[0]) if len(js) == len(bs) > 1 else bs
            for c, (kind, q, j) in zip(order, mapped(A, js, bs, overlap=bool(js and bs) and fits(A, js, bs, median))):
                if kind != "invented" and len(j) == 1:
                    ch = char_of(glyphs, c)
                    if ch:
                        said.setdefault(j[0], set()).add(ch)
                        said_line.setdefault(j[0], i)
                        said_font.setdefault(j[0], set()).add(char_of(glyphs, c, 5))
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
    swapped, swap_tested, swap_fit = swaps(A, said, scan_mask, wd, said_font) if said else ([], 0, None)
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
    shape_pairs, shape_labelled = disagreements(A, said, scan_mask)
    shape = len(shape_pairs)
    for j, other in shape_pairs:
        print(f"S L{said_line[j]} shape {next(iter(said[j]))} {next(iter(said[other]))} {A[j][0]} {A[j][1]}", file=out)
    pop, owner = set(text_like), {}
    for i, js in own.items():
        for j in js:
            if j in pop:
                owner.setdefault(j, i)
    held = collections.Counter(owner.values())
    lost = collections.Counter(owner[j] for j in missing if j in owner)
    cost, capped, capped_comps = len(missing) - sum(lost.values()), 0, 0
    for i in set(held) | set(found):
        f = found[i] + lost[i]
        if held[i] and f >= held[i]:
            capped += 1
            capped_comps += held[i]
            print(f"N L{i} CAPPED {f} {held[i]}", file=out)
        cost += min(f, held[i]) if held[i] else f
    cost += sum(free.values())                       # never under a cap
    res = dict(comps=n, missing=len(missing), invented=invented, holes=holes, rendered=rendered, lines=len(lv),
               lines_judged=judged, picture=len(picture), not_set=not_set, unplaced=unplaced, unsettable=len(unset), capped=capped, shape=shape,
               shape_labelled=shape_labelled,
               capped_comps=capped_comps, swaps=len(swapped), swap_tested=swap_tested, invented_paper=sum(free.values()),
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
    pfit = page_fit(A, scan_mask, wd, big)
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
