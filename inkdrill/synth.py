"""synth.py -- synthetic scan pages with exact per-glyph truth (format synth1; fields agreed with eqlists 2026-12-27).

A page is set by inkdrill's TeX layout (texline, latexmath, texmath: tex.web's arithmetic), walked once for every
glyph's and rule's position, and drawn from the same Type 1 outlines (aarender), so the truth cannot disagree with the
ink. Content: synthtext (own word lists and formula grammar, MIT). See ALGORITHM.md "inkdrill/synth.py".

    python3 -m inkdrill.synth OUTDIR [--pages N] [--seed S] [--dpi D]

G1  every glyph of a page is in truth.json with its exact outline box (ink_px), TFM box (adv_px), baseline origin,
    label, glyph name, LaTeX symbol, font, size, face, mode and font command; every rule likewise; every clean-ink
    pixel (coverage >= 0.5) has an owner in owner.pgm, and lies inside its owner's ink box (or rule box)
G2  owner rule: a pixel belongs to the glyph or rule that covers most of it; ties to the lower index. Glyph k is value
    k + 1, rule r is G + 1 + r (G glyphs); 0 is paper. ink_px_count and shared_px_count make overlaps visible
G3  each formula's mexpr (pdfreader's MxNode kinds and roles) has every glyph and bar of the formula on one leaf, and
    no glyph of another formula or of its equation number
G4  the same seed and dpi give the same bytes
Known limits: fonts EC/CM, Times/CM or Times/mathptmx (--text); one or two columns; no \\sqrt \\mathbb \\mathcal;
\\left only as cases' brace; char accents only.
"""
from __future__ import annotations

import json
import os
import random
import re
import sys

from . import aarender as A
from . import charstring as CS
from . import latexmath as L
from . import pdfwrite as W
from . import scan
from . import synthtext as ST
from . import texline as TL
from . import texmath as X
from . import type1
from . import vf as VF
from .texmath import Box, Char, Glue, Kern, Rule, hpack, vpack

PT = 65536
INCH = 4736286                                      # TeX's 1in in sp (§458: 7227/100 pt)
#: LaTeX's article 10pt, one-sided, in sp, recorded from pdflatex (ALGORITHM.md "geometry and two columns"):
#: (paper, columns) -> (paperwidth, paperheight, textheight, \oddsidemargin, \topmargin, \columnwidth)
LATEX = {("letter", 1): (40258437, 52099153, 36044800, 4063232, 1048576, 22609920),
         ("letter", 2): (40258437, 52099153, 36044800, 0, 1048576, 15040512),
         ("a4", 1): (39158276, 55380990, 39190528, 3473408, 1114112, 22609920),
         ("a4", 2): (39158276, 55380990, 39190528, 0, 1114112, 14483456)}
HEADHEIGHT, HEADSEP, TOPSKIP, MAXDEPTH, COLUMNSEP = 12 * PT, 25 * PT, 10 * PT, 5 * PT, 10 * PT


class Geo:
    """a page's geometry: paper size, column width and \\textheight, each column's left edge, the text's top"""
    def __init__(self, paper="letter", columns=1):
        pw, ph, th, odd, topm, cw = LATEX[(paper, columns)]
        self.paper, self.columns, self.pw, self.ph, self.width, self.height = paper, columns, pw, ph, cw, th
        self.left = [INCH + odd + c * (cw + COLUMNSEP) for c in range(columns)]
        self.top = INCH + topm + HEADHEIGHT + HEADSEP


#: noise model -> (paper, aarender model, dpi it was fitted at)
MODELS = {"printscan1": ("letter", A.SCAN1, 300), "ibm1": ("a4", A.IBM1, 175)}
PARINDENT, BASELINE, LINESKIP, DISPSKIP = 15 * PT, 12 * PT, PT, 10 * PT
JOT, MULTLINEGAP, QUAD = 3 * PT, 10 * PT, 10 * PT   # amsmath's \jot, \multlinegap; the tag's minimum gap
FACE = {"ecrm": "upright", "ptmr8t": "upright", "ecbx": "bold", "ecti": "italic", "ecbi": "bold italic",
        "ptmb8t": "bold", "ptmri8t": "italic", "ptmbi8t": "bold italic", "cmbx": "bold", "cmti": "italic",
        "ptmb7t": "bold", "ptmri7t": "italic", "zptmcm7t": "upright", "zptmcm7m": "italic", "zptmcm7y": "upright",
        "zptmcm7v": "upright", "cmr": "upright", "cmmi": "italic", "cmsy": "upright", "cmex": "upright"}
OWNER_RULE = "the glyph or rule covering most of the pixel; ties to the lower index"


# ---------------------------------------------------------------- mexpr from noads (before they are set)

class Reg:
    """what the mexpr builder learned: leaf -> (formula dict, SYM node), fraction noad -> (formula dict, FRAC node).
    A formula is numbered only once it is placed (place()): a line that did not fit leaves no formula behind"""
    def __init__(self):
        self.leaf, self.frac, self.keep = {}, {}, []


def _node(kind, label="", style=""):
    return {"kind": kind, "label": label, "style": style, "kids": []}


def _kid(node, role, child):
    if child is not None: node["kids"].append({"role": role, "node": child})


def _field(fld, reg, f, disp):
    if fld is None: return None
    if fld[0] in ("char", "text"):
        leaf = fld[3]
        if id(leaf) not in reg.leaf:
            n = _node("SYM", leaf.tok, leaf.cmd or ""); n["glyphs"] = []
            reg.leaf[id(leaf)] = (f, n); reg.keep.append(leaf)
        return reg.leaf[id(leaf)][1]
    return _list(fld[1], reg, f, disp) if fld[0] == "mlist" else None


def _list(lst, reg, f, disp):
    items = []
    for q in lst:
        n = _noad(q, reg, f, disp) if isinstance(q, X.Noad) else None
        if n is None or (n["kind"] == "ROW" and not n["kids"]): continue        # amsmath's {} sets nothing
        if not (items and items[-1] is n): items.append(n)                        # \sin: one leaf, three glyphs
    if len(items) == 1: return items[0]
    row = _node("ROW")
    for n in items: _kid(row, "item", n)
    return row


def _noad(q, reg, f, disp):
    if q.type == X.FRAC:
        n = _node("FRAC", "\\frac"); n["rule"] = None
        _kid(n, "num", _field(q.num, reg, f, disp)); _kid(n, "den", _field(q.den, reg, f, disp))
        reg.frac[id(q)] = (f, n); reg.keep.append(q)
        return n
    base = _field(q.nuc, reg, f, disp)
    if q.accent is not None:                                  # ACCENT: the base, the accent above it
        acc = _node("ACCENT", q.accent[3].tok)
        _kid(acc, "base", base); _kid(acc, "accent", _field(q.accent, reg, f, disp))
        base = acc
    if q.sub is None and q.sup is None: return base
    n = _node("SCRIPT")
    n["_limits"] = q.type == X.OP and (q.limits == "limits" or (q.limits == "normal" and disp))
    _kid(n, "base", base); _kid(n, "sub", _field(q.sub, reg, f, disp)); _kid(n, "sup", _field(q.sup, reg, f, disp))
    return n


# ---------------------------------------------------------------- composition

class Page:
    def __init__(self, text="ecrm1000", math="cm"):
        self.items, self.lines, self.formulas, self.reg, self.idx = [], [], [], Reg(), {}
        self.text, self.math = text, math                  # the T1 text font (texline.TEXT), the maths family


def _formula(pg, latex, kind, ml):
    fm = {"kind": kind, "latex": latex, "number": None, "reason": None, "mexpr": None}
    fm["mexpr"] = _list(ml, pg.reg, fm, kind == "display")
    return fm


def _text_box(pg, src, indent, justify, width):
    ids = []
    hl = TL.hlist(src, on_formula=lambda v, ml: ids.append(_formula(pg, v, "inline", ml)), text=pg.text,
                  math=pg.math)
    hl = ([Box("h", PARINDENT)] if indent else []) + hl
    b = hpack(hl, width) if justify else hpack(hl)
    return b, ids


def _fits(toks, k, indent, width, text="ecrm1000", math="cm"):
    try:
        return hpack(([Box("h", PARINDENT)] if indent else []) + TL.hlist(" ".join(toks[:k]), text=text, math=math)).w <= width
    except X.Unsupported:
        return False


def fill(toks, indent, width, text="ecrm1000", math="cm"):
    """the largest prefix of toks that fits width (binary search: log2(len) settings, no word-by-word loop)"""
    lo, hi = 0, len(toks)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if _fits(toks, mid, indent, width, text, math): lo = mid
        else: hi = mid - 1
    return lo


def _number(fm, number, text="ecrm1000"):
    """the equation number's box; its glyphs go to formulas[f].number, never to the formula's glyphs"""
    nl = TL.hlist("(%d)" % number, text=text)
    for n in nl:
        if isinstance(n, Char): n.src = ("number", fm)
    fm["number"] = {"glyphs": [], "text": "(%d)" % number}
    return hpack(nl)


def _display_box(pg, latex, number, width):
    """a one-row display centred in width, or None when its natural width (number and a quad included) exceeds it"""
    ml = L.parse(L.tokens(latex))
    fm = _formula(pg, latex, "display", ml)
    fb = hpack(X.Setter(L.fonts(pg.math)).mlist_to_hlist(ml, X.D, False))
    row = [Glue(0, PT, 1), fb, Glue(0, PT, 1)]
    if number is not None: row.append(_number(fm, number, pg.text))
    if hpack(row).w + (QUAD if number is not None else 0) > width: return None
    return [("display", hpack(row, width), latex, [fm], DISPSKIP)]


def _scaled(x, f):
    """x times a decimal fraction as TeX scans it (§452-455: f = round_decimals, xn_over_d truncating)"""
    return x * f // 65536


#: amsmath's cases: \\arraystretch 1.2 times LaTeX's \\strutbox (.7 and .3 of \\baselineskip 12pt), as TeX scans them;
#: the brace: \\{ = cmsy 0x66, cmex 0x08 (fam 2 and 3)
STRUT_H, STRUT_D = _scaled(12 * PT, 45875), _scaled(12 * PT, 19661)
AR_H, AR_D = STRUT_H + _scaled(STRUT_H, 13107), STRUT_D + _scaled(STRUT_D, 13107)
BRACE, NULL_DELIM = (2, 0x66, 3, 0x08), (0, 0, 0, 0)


def _cases_array(pg, fm, rows):
    """the array @{}l@{\\quad}l@{} of cases: cells in text style, each row on \\@arstrut, rows touching (\\baselineskip and
    \\lineskip 0), vcentred on the axis (§736). -> (cells' mexpr per row, the box)"""
    st, cells, boxes = X.Setter(L.fonts(pg.math)), [], []
    for rw in rows:
        pr = []
        for src in rw:
            ml = L.parse(L.tokens(src))
            pr.append((_list(ml, pg.reg, fm, False), hpack(st.mlist_to_hlist(ml, X.T, False))))
        cells.append([m for m, _ in pr if m is not None]); boxes.append([b for _, b in pr])
    w1, w2 = max(b[0].w for b in boxes), max(b[1].w for b in boxes)
    out = []
    for b1, b2 in boxes:
        row = hpack([b1, Kern(w1 - b1.w + TL.font(pg.text).param[6]), b2, Kern(w2 - b2.w)])
        row.h, row.d = max(row.h, AR_H), max(row.d, AR_D)
        out.append(row)
    v = vpack(out)
    delta = v.h + v.d
    v.h = st.F.sy(X.D, 22) + X.half(delta); v.d = delta - v.h
    return cells, v


def _cases_box(pg, lhs, rows, number, width):
    """'lhs \\begin{cases} ... \\end{cases}' as one display row: \\left\\{ grown to the array (§762), \\right. a null
    delimiter, the group an inner noad after the relation. mexpr: the left side's items, the brace (SYM \\{, cmd
    \\left), the GRID. None when overfull"""
    latex = "%s \\begin{cases}%s\\end{cases}" % (lhs, " \\\\ ".join("%s & %s" % rw for rw in rows))
    fm = {"kind": "display", "latex": latex, "number": None, "reason": None, "mexpr": None}
    line = [Glue(0, PT, 1), _cases_formula(pg, fm, lhs, rows), Glue(0, PT, 1)]
    if number is not None: line.append(_number(fm, number, pg.text))
    if hpack(line).w + (QUAD if number is not None else 0) > width: return None
    return [("display", hpack(line, width), latex, [fm], DISPSKIP)]


def _cases_formula(pg, fm, lhs, rows):
    """the formula's box in display style; sets fm's mexpr"""
    st = X.Setter(L.fonts(pg.math))
    ml = L.parse(L.tokens(lhs))
    left = _list(ml, pg.reg, fm, True)
    cells, arr = _cases_array(pg, fm, rows)
    leaf = L.Leaf("\\{", "\\left")
    brace = _node("SYM", "\\{", "\\left"); brace["glyphs"] = []
    pg.reg.leaf[id(leaf)] = (fm, brace); pg.reg.keep.append(leaf)
    lb = st.var_delimiter(BRACE, X.D, st.left_right(arr.h, arr.d, X.D), leaf)
    inner = X.Noad(X.INNER, ("box", hpack([lb, arr, st.var_delimiter(NULL_DELIM, X.D, 0)])))
    fb = hpack(st.mlist_to_hlist(list(ml) + [inner], X.D, False))
    row = _node("ROW")
    for n in (left["kids"] if left["kind"] == "ROW" else [{"node": left}]): _kid(row, "item", n["node"])
    _kid(row, "item", brace); _kid(row, "item", _grid(cells))
    fm["mexpr"] = row
    return fb


def _cell(pg, fm, src):
    """one cell of a block, in display style: its noads' mexpr and its box"""
    ml = L.parse(L.tokens(src))
    return _list(ml, pg.reg, fm, True), hpack(X.Setter(L.fonts(pg.math)).mlist_to_hlist(ml, X.D, False))


def _grid(cells):
    """GRID: each row's cells (role cell), then an inkless rowend"""
    g = _node("GRID")
    for row in cells:
        for c in row: _kid(g, "cell", c)
        _kid(g, "rowend", _node("ROW"))
    return g


def _block_box(pg, kind, rows, number, width):
    """a display of several rows: 'aligned' (cells right | left at the relation, amsmath's {} before the right
    cell, the number on the last row) or 'multline' (first row flush left, last flush right before the number,
    \\multlinegap 10pt). One formula over all rows; rows after the first are kind 'drow', \\jot apart. None when
    a row's natural width exceeds width"""
    if kind == "aligned":
        latex = "\\begin{aligned}" + " \\\\ ".join("%s &%s" % rw for rw in rows) + "\\end{aligned}"
    else:
        latex = "\\begin{multline}" + " \\\\ ".join(rows) + "\\end{multline}"
    fm = {"kind": "display", "latex": latex, "number": None, "reason": None, "mexpr": None}
    cells, boxes = [], []
    for rw in rows:
        parts = [_cell(pg, fm, rw[0]), _cell(pg, fm, "{}" + rw[1])] if kind == "aligned" else [_cell(pg, fm, rw)]
        cells.append([m for m, _ in parts if m is not None]); boxes.append([b for _, b in parts])
    fm["mexpr"] = _grid(cells)
    nb = _number(fm, number, pg.text) if number is not None else None
    tag = nb.w + QUAD if nb is not None else 0
    rows_out = _aligned_rows(boxes, nb, tag, width) if kind == "aligned" else _multline_rows(boxes, nb, width)
    if rows_out is None: return None
    srcs = [" & ".join(rw) if kind == "aligned" else rw for rw in rows]
    return [("display" if i == 0 else "drow", b, srcs[i], [fm], DISPSKIP if i == 0 else JOT)
            for i, b in enumerate(rows_out)]


def _aligned_rows(boxes, nb, tag, width):
    w1, w2 = max(b[0].w for b in boxes), max(b[1].w for b in boxes)
    if w1 + w2 + 2 * tag > width: return None
    left, out = (width - w1 - w2) // 2, []
    for i, (lb, rb) in enumerate(boxes):
        row = [Kern(left + w1 - lb.w), lb, rb, Glue(0, PT, 1)]
        if i == len(boxes) - 1 and nb is not None: row.append(nb)
        out.append(hpack(row, width))
    return out


def _multline_rows(boxes, nb, width):
    out, n = [], len(boxes)
    for i, (b,) in enumerate(boxes):
        row = [Kern(MULTLINEGAP), b, Glue(0, PT, 1)] if i == 0 else [Glue(0, PT, 1), b]
        if i == n - 1: row += [Kern(QUAD), nb] if nb is not None else [Kern(MULTLINEGAP)]
        if hpack(row).w > width: return None
        out.append(hpack(row, width))
    return out


def compose(r, lang, geo=None, mix="prose", text="ecrm1000", math="cm"):
    """a page of paragraphs and displays filling each column to \\textheight in turn; each item keeps its gap above
    (§679, display skips) and its column"""
    geo = geo or Geo()
    p_disp, p_num, cuts = MIXES[mix]
    form, one = FORMS[mix]
    pg, num, col = Page(text, math), r.randint(1, 30), Column(0)
    while True:
        nl = r.randint(2, 7)
        disp = r.random() < p_disp
        boxes, src = [], ""
        for k in range(nl):
            got = _line(pg, r, lang, k == 0, k == nl - 1, k == 0 or src.endswith("."), geo.width, form)
            if got is None: continue
            src, b, ids = got
            boxes.append([("line", b, src, ids, 0)])
        if disp:
            numbered = r.random() < p_num
            group = _display(pg, r, num if numbered else None, geo.width, cuts, one)
            if group is not None:
                num += numbered
                boxes.insert(r.randint(1, len(boxes)), group)
        for group in boxes:
            while not col.place(pg, group, geo.height):
                if col.c + 1 == geo.columns: return pg
                col = Column(col.c + 1)


#: the loosest justified line kept: glue set ratio 2 (TeX's badness 800); a looser one is drawn again, up to 6 times
LOOSE, TRIES = 2.0, 6


def _line(pg, r, lang, indent, last, cap, width, form=None):
    """one text line: the largest token prefix that fits, justified unless last (then cut to 20-90 %); a justified
    line looser than LOOSE is drawn again (TeX would hyphenate or break elsewhere; a narrow column makes this common)"""
    for _ in range(TRIES):
        toks = ST.tokens(r, lang, 24, cap, form)
        n_fit = fill(toks, indent, width, pg.text, pg.math)       # measured in the fonts it is set in
        if n_fit == 0: b = None; continue          # the first token alone is too wide (a long inline formula)
        if last: n_fit = max(1, int(n_fit * r.uniform(0.2, 0.9)))
        src = " ".join(toks[:n_fit])
        b, ids = _text_box(pg, src, indent, not last, width)
        if last or not b.glue or b.glue[2] <= LOOSE: break
    if b is None: return None                      # nothing fitted in TRIES draws: the line is left out
    return src, b, ids


#: display mixes: (share of paragraphs with a display, share numbered, cumulative cuts single | aligned | multline |
#: cases). prose is version 1's (its pages unchanged); blocks is the focused set (coordinator 2026-12-27: block
#: displays, numbers off the relation row, cases)
#: glyphs is the confusable-pair set (coordinator 2026-12-27): inline formulas and one-row displays from
#: synthtext.confusable, inline at 0.25 of words. FORMS: the inline (maker, share) and the one-row display maker
MIXES = {"prose": (0.5, 0.4, (0.5, 0.8, 1.0)), "blocks": (1.0, 0.8, (0.1, 0.45, 0.65)), "glyphs": (0.6, 0.4, (1.0,) * 3)}
FORMS = {"prose": (None, ST.display), "blocks": (None, ST.display),
         "glyphs": ((ST.confusable, 0.25), lambda r: ST.confusable(r) + " " + r.choice(ST.REL[:6]) + " " + ST.confusable(r))}


def _display(pg, r, number, width, cuts=MIXES["prose"][2], one=ST.display):
    """a display: one row (made by one), an aligned block, a continued (multline) display, or cases; None if it is
    overfull"""
    k = r.random()
    if k < cuts[0]: return _display_box(pg, one(r), number, width)
    if k < cuts[1]: return _block_box(pg, "aligned", ST.aligned(r), number, width)
    if k < cuts[2]: return _block_box(pg, "multline", ST.multline(r), number, width)
    lhs, rows = ST.cases(r)
    return _cases_box(pg, lhs, rows, number, width)


class Column:
    """one column's state while it fills: its index, the previous item's kind and depth, the page total so far"""
    def __init__(self, c):
        self.c, self.kind, self.d, self.total = c, None, None, 0

    def place(self, pg, group, height):
        """the group's items with their gaps (interline glue §679, display skips, \\jot), all or none: a block is
        never split. A column's first box sits max(\\topskip - height, 0) below its top, the glue above it gone
        (§1000); a box fits while total + gap + height + max(0, depth - \\maxdepth) <= \\textheight (§1008)"""
        items, total, pk, pd = [], self.total, self.kind, self.d
        for kind, b, src, ids, skip in group:
            if pd is None:
                gap = max(TOPSKIP - b.h, 0)
            else:
                if pk in ("display", "drow") and kind != "drow": skip += DISPSKIP     # \\belowdisplayskip
                gap = skip + max(BASELINE - pd - b.h, LINESKIP)
                total += pd
            if total + gap + b.h + max(0, b.d - MAXDEPTH) > height: return False
            items.append((kind, b, src, ids, gap, self.c)); total += gap + b.h; pk, pd = kind, b.d
        pg.items.extend(items)
        self.total, self.kind, self.d = total, pk, pd
        return True


# ---------------------------------------------------------------- one walk: every char and rule placed (§619-629)

def _glue_w(n, box, acc):
    """a glue's width in a set box, rounding the running total as hlist_out does (§625)"""
    w = n.w
    g = box.glue
    if g and g[2]:
        sign, order, ratio = g
        if sign > 0 and n.sto == order:
            acc[0] += n.st; new = int(round(ratio * acc[0])); w += new - acc[1]; acc[1] = new
        elif sign < 0 and n.sho == order:
            acc[0] -= n.sh; new = int(round(ratio * acc[0])); w += new - acc[1]; acc[1] = new
    return w


def hlist_out(box, h, v, out):
    acc = [0.0, 0]
    for n in box.list:
        if isinstance(n, Char): out.append(("char", n, h, v)); h += n.w
        elif isinstance(n, Box):
            if n.kind == "h": hlist_out(n, h, v + n.shift, out)
            else: vlist_out(n, h, v + n.shift - n.h, out)
            h += n.w
        elif isinstance(n, Rule):
            rh = box.h if n.h is None else n.h; rd = box.d if n.d is None else n.d
            out.append(("rule", n, h, v - rh, n.w, rh + rd)); h += n.w
        elif isinstance(n, Glue): h += _glue_w(n, box, acc)
        elif isinstance(n, Kern): h += n.w


def vlist_out(box, h, top, out):
    acc, v = [0.0, 0], top
    for n in box.list:
        if isinstance(n, Box):
            if n.kind == "h": v += n.h; hlist_out(n, h + n.shift, v, out); v += n.d
            else: vlist_out(n, h + n.shift, v, out); v += n.h + n.d
        elif isinstance(n, Rule):
            w = box.w if n.w is None else n.w
            out.append(("rule", n, h, v, w, n.h + n.d)); v += n.h + n.d
        elif isinstance(n, Glue): v += _glue_w(n, box, acc)
        elif isinstance(n, Kern): v += n.w


# ---------------------------------------------------------------- outlines and labels

class Outlines:
    """per TFM: its Type 1 program and encoding; per (tfm, size, code, dpi): the flattened outline about the origin"""
    def __init__(self, dpi):
        self.k, self.fonts, self.glyphs = dpi / 72.27 / PT, {}, {}

    def _font(self, tfm):
        if tfm not in self.fonts:
            ps, enc, ff = W.font_map()[tfm]
            prog = type1.load(W.kpse(ff))
            self.fonts[tfm] = (prog, W.read_enc(enc) if enc else None)
        return self.fonts[tfm]

    def glyph(self, f, code):
        """(polygons about the origin in px, glyph name, label); a virtual font (vf.py) draws its packet's base glyphs
        at their offsets, under the T1 name of its own code"""
        key = (f.name, f.size, code)
        if key not in self.glyphs:
            v = VF.load(f.name, f.size)
            self.glyphs[key] = self._virtual(f, code, v) if v else self._real(f.name, f.size, code)
        return self.glyphs[key]

    def _real(self, tfm, size, code):
        key = (tfm, size, code)
        if key not in self.glyphs:
            prog, names = self._font(tfm)
            name = names[code] if names else prog.encoding.get(code)
            s, k = size / 1000.0, self.k
            sl, ex = _effect(tfm)
            polys = scan.flatten(CS.outline(prog, name).contours,
                                 lambda x, y: ((ex * x + sl * y) * s * k, -y * s * k))
            self.glyphs[key] = (polys, name, _label(name, tfm))
        return self.glyphs[key]

    def _virtual(self, f, code, v):
        chars, rules = v.packet(code)
        if rules: raise ValueError("%s code %d draws a rule: no VF rule is set in version 2" % (f.name, code))
        k, polys = self.k, []
        for bn, bs, c, h, dv in chars:
            for p in self._real(bn, bs, c)[0]: polys.append([(x + h * k, y + dv * k) for x, y in p])
        enc = _encoding_font(f.name)
        if enc:                                          # not T1: named as its encoding names the code (OMS 6 is
            prog, names = self._font(enc)                # \pm in cmsy10 and in zptmcm7y alike, never T1's ring)
            name = names[code] if names else prog.encoding.get(code)
            return polys, name, _label(name, enc)
        if T1_NAMES[0] is None: T1_NAMES[0] = W.read_enc("cm-super-t1.enc")
        name = T1_NAMES[0][code]
        return polys, name, _label(name, "ecrm1000")


#: the T1 glyph names (cm-super-t1.enc), read once: a virtual T1 font's codes are named by them
T1_NAMES = [None]
#: a virtual font's encoding (its name's last two letters, fontname's scheme) -> the CM font whose own encoding names
#: the codes: OML, OMS, OMX, OT1 (OT1 italic: cmti10, whose code 36 is the pound sign). T1 (8t): cm-super's T1 names
ENCODING_FONT = {"7m": "cmmi10", "7y": "cmsy10", "7v": "cmex10", "7t": "cmr10"}


def _encoding_font(vf_name):
    """the CM font naming a virtual font's codes, or None for T1"""
    e = vf_name[-2:]
    if e == "8t" or vf_name.endswith("-t1"): return None     # fontname's 8t; autoinst's -t1 (DejaVuSerif-tlf-t1)
    if e == "7t" and vf_name[-3] == "i": return "cmti10"      # ptmri7t, ptmbi7t
    if e not in ENCODING_FONT: raise ValueError("%s: no encoding known for a virtual font named so" % vf_name)
    return ENCODING_FONT[e]
#: tfm -> (SlantFont, ExtendFont) from pdftex.map's quoted effects (psyro: " .167 SlantFont "), read once
_EFFECTS = {}


def _effect(tfm):
    """a map line's slant and extension (dvips map syntax): the outline is set as (ex x + sl y, y)"""
    if not _EFFECTS:
        _EFFECTS[None] = (0.0, 1.0)
        for line in W._read(W.kpse("pdftex.map")).decode("latin-1").splitlines():
            q = re.match(r'(\S+)\s.*?"([^"]*)"', line)
            if not q: continue
            sl = re.search(r"(-?[\d.]+)\s+SlantFont", q.group(2))
            ex = re.search(r"(-?[\d.]+)\s+ExtendFont", q.group(2))
            if sl or ex: _EFFECTS[q.group(1)] = (float(sl.group(1)) if sl else 0.0, float(ex.group(1)) if ex else 1.0)
    return _EFFECTS.get(tfm, (0.0, 1.0))


def _label(name, tfm):
    u = W.glyph_unicode(name, tfm)
    return "".join(chr(int(c, 16)) for c in u) if u else ""


def _box(pts):
    return [min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)]


def _union(boxes):
    boxes = [b for b in boxes if b]
    if not boxes: return None
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def _face(tfm):
    return FACE[tfm.rstrip("0123456789")]


# ---------------------------------------------------------------- truth

def place(pg, ol, geo=None):
    """walk each item of the page: glyph and rule records (px), their polygons, and the lines (each column from
    the text's top, at its own left edge)"""
    geo = geo or Geo()
    glyphs, rules, polys, rpolys = [], [], [], []
    seen = set()
    pg.formulas = [fm for item in pg.items for fm in item[3] if not (id(fm) in seen or seen.add(id(fm)))]
    pg.idx = {id(fm): f for f, fm in enumerate(pg.formulas)}
    k, v, col = ol.k, geo.top, 0
    for i, (kind, b, src, ids, gap, c) in enumerate(pg.items):
        if c != col: v, col = geo.top, c
        v += gap + b.h
        out = []
        hlist_out(b, geo.left[c], v, out)
        first = len(glyphs)
        for op in out:
            if op[0] == "char": _glyph(pg, ol, op, i, glyphs, polys)
            else: _rule(pg, op, i, k, rules, rpolys)
        ink = [g["ink_px"] for g in glyphs[first:]] + [r["box_px"] for r in rules if r["line"] == i]
        pg.lines.append({"box_px": _union(ink), "baseline_px": v * k, "glyphs": list(range(first, len(glyphs))),
                         "latex": src, "formulas": [pg.idx[id(fm)] for fm in ids], "column": c})
        for fm in ids: fm.setdefault("lines", []).append(i)
        v += b.d
    return glyphs, rules, polys, rpolys


def _glyph(pg, ol, op, line, glyphs, polys):
    _, ch, h, v = op
    k = ol.k
    shape, name, label = ol.glyph(ch.font, ch.c)
    x0, y0 = h * k, v * k
    pp = [[(x + x0, y + y0) for x, y in p] for p in shape]
    src, f, tex, cmd = ch.src, None, label, None
    if isinstance(src, L.Leaf):
        fm, node = pg.reg.leaf[id(src)]
        f = pg.idx[id(fm)]
        node["glyphs"].append(len(glyphs)); tex, cmd = src.tok, src.cmd
    elif isinstance(src, tuple):
        src[1]["number"]["glyphs"].append(len(glyphs))
    pts = [q for p in pp for q in p]
    glyphs.append({"ink_px": _box(pts) if pts else None,
                   "adv_px": [x0, (v - ch.h) * k, (h + ch.w) * k, (v + ch.d) * k], "origin_px": [x0, y0],
                   "label": label, "name": name, "tex": tex, "font": ch.font.name, "size_pt": ch.font.size / PT,
                   "face": _face(ch.font.name), "mode": "math" if f is not None else "text", "cmd": cmd,
                   "line": line, "formula": f})
    polys.append(pp)


def _rule(pg, op, line, k, rules, polys):
    _, rl, h, top, w, ht = op
    box = [h * k, top * k, (h + w) * k, (top + ht) * k]
    if rl.src is None or id(rl.src) not in pg.reg.frac:
        raise ValueError("a rule that is no fraction bar: version 1 sets no other")
    fm, node = pg.reg.frac[id(rl.src)]
    f = pg.idx[id(fm)]
    node["rule"] = len(rules)
    rules.append({"box_px": box, "formula": f, "line": line, "role": "fracbar"})
    polys.append([[(box[0], box[1]), (box[2], box[1]), (box[2], box[3]), (box[0], box[3])]])


def _head(n):
    """the endpoint a node hangs from: its first glyph, or a fraction's bar"""
    if n is None: return None
    if n["kind"] == "SYM": return ("from", n["glyphs"][0]) if n["glyphs"] else None
    if n["kind"] == "FRAC": return ("from_rule", n["rule"]) if n["rule"] is not None else None
    return _head(n["kids"][0]["node"]) if n["kids"] else None


SCRIPT_REL = {("sub", False): "sub", ("sup", False): "sup", ("sub", True): "below", ("sup", True): "above"}


def relations(n, out):
    """meg's relations (right, sub, sup, above, below) from the tree; inkless signs by their rule"""
    kids = n["kids"]
    pairs = []
    if n["kind"] == "ROW":
        pairs = [(_head(a["node"]), _head(b["node"]), "right") for a, b in zip(kids, kids[1:])]
    elif n["kind"] == "SCRIPT":
        base = _head(kids[0]["node"]) if kids and kids[0]["role"] == "base" else None
        pairs = [(base, _head(c["node"]), SCRIPT_REL[c["role"], n["_limits"]]) for c in kids if c["role"] != "base"]
    elif n["kind"] == "GRID":
        rows, cur = [], []
        for c in kids:
            if c["role"] == "rowend": rows.append(cur); cur = []
            else: cur.append(_head(c["node"]))
        pairs = [(a, b, "right") for row in rows for a, b in zip(row, row[1:])]
        firsts = [next((h for h in row if h), None) for row in rows]           # an empty cell keeps its column
        pairs += [(a, b, "below") for a, b in zip(firsts, firsts[1:])]
    elif n["kind"] == "ACCENT":
        pairs = [(_head(kids[0]["node"]), _head(kids[1]["node"]), "above")] if len(kids) == 2 else []
    elif n["kind"] == "FRAC":
        bar = ("from_rule", n["rule"]) if n["rule"] is not None else None
        pairs = [(bar, _head(c["node"]), "above" if c["role"] == "num" else "below") for c in kids]
    for a, b, rel in pairs:
        if a and b:
            out.append({a[0]: a[1], ("to" if b[0] == "from" else "to_rule"): b[1], "rel": rel})
    for c in kids: relations(c["node"], out)


def _strip(n):
    n.pop("_limits", None)
    for c in n["kids"]: _strip(c["node"])
    return n


def finish(pg, glyphs, rules):
    by_f = [([], []) for _ in pg.formulas]                     # one pass over glyphs and rules, no formula x glyph
    for k, g in enumerate(glyphs):
        if g["formula"] is not None: by_f[g["formula"]][0].append(k)
    for r, ru in enumerate(rules):
        if ru["formula"] is not None: by_f[ru["formula"]][1].append(r)
    for f, fm in enumerate(pg.formulas):
        gs, rs = by_f[f]
        fm["glyphs"], fm["rules"] = gs, rs
        fm["box_px"] = _union([glyphs[k]["ink_px"] for k in gs] + [rules[r]["box_px"] for r in rs])
        rel = []
        if fm["mexpr"] is not None: relations(fm["mexpr"], rel)
        fm["relations"] = rel
        fm["mexpr"] = _strip(fm["mexpr"]) if fm["mexpr"] is not None else None
        fm.setdefault("lines", [])


# ---------------------------------------------------------------- image, owner map, files

CLEAN = {"paper": 255.0, "ink": 0.0, "sigma": 0.0, "noise": 0.0, "speckle": 0.0}


def _window(pp, w, h):
    pts = [q for p in pp for q in p]
    if not pts: return None
    x0, y0 = max(0, int(min(q[0] for q in pts)) - 1), max(0, int(min(q[1] for q in pts)) - 1)
    x1, y1 = min(w, int(max(q[0] for q in pts)) + 2), min(h, int(max(q[1] for q in pts)) + 2)
    return (x0, y0, x1, y1) if x1 > x0 and y1 > y0 else None


def owners(elems, clean, w, h):
    """G2: per pixel the element covering most of it (strict >, in index order: ties to the lower index), kept only
    where the clean page has ink (byte <= 127, the threshold a reader of clean.pgm uses). Per element: ink_px_count,
    the ink pixels it owns, and shared_px_count, the ink pixels it covers that another element covers too"""
    from array import array
    n = w * h
    best, own, cnt = array("f", [0.0]) * n, array("H", [0]) * n, array("B", [0]) * n
    local = []
    for e, pp in enumerate(elems):
        win = _window(pp, w, h)
        cov = None
        if win is not None:
            x0, y0, x1, y1 = win
            cov = A.coverage([[(x - x0, y - y0) for x, y in p] for p in pp], x1 - x0, y1 - y0)
            _vote(e, win, cov, w, best, own, cnt)
        local.append((win, cov))
    for idx in range(n):
        if own[idx] and clean[idx] > 127: own[idx] = 0
    inkn, shared = [0] * len(elems), [0] * len(elems)
    for e, (win, cov) in enumerate(local):
        if win is None: continue
        x0, y0, x1, y1 = win; ww = x1 - x0
        for j in range(y1 - y0):
            row = (y0 + j) * w + x0
            for i in range(ww):
                idx = row + i
                if cov[j * ww + i] > 0.0 and clean[idx] <= 127:
                    inkn[e] += own[idx] == e + 1; shared[e] += cnt[idx] > 1
    return own, inkn, shared


def _vote(e, win, cov, w, best, own, cnt):
    x0, y0, x1, y1 = win; ww = x1 - x0
    for j in range(y1 - y0):
        row = (y0 + j) * w + x0
        for i in range(ww):
            c = cov[j * ww + i]
            if c > 0.0:
                idx = row + i
                if cnt[idx] < 255: cnt[idx] += 1
                if c > best[idx]: best[idx] = c; own[idx] = e + 1


def _pgm(path, w, h, data, maxval=255):
    with open(path, "wb") as fh:
        fh.write(b"P5\n%d %d\n%d\n" % (w, h, maxval)); fh.write(data)


#: a maths font's family by its name (before the size): CM's and mathptmx's virtual ones
FAMILY_OF = {"cmr": 0, "zptmcm7t": 0, "cmmi": 1, "zptmcm7m": 1, "cmsy": 2, "zptmcm7y": 2, "cmex": 3, "zptmcm7v": 3,
             "cmbx": 4, "ptmb7t": 4, "cmti": 5, "ptmri7t": 5}
CM_OF_FAMILY = ("cmr10", "cmmi10", "cmsy10", "cmex10", "cmbx10", "cmti10")


def misnamed(glyphs, ol):
    """always-on guard: maths glyphs set as their token's own math char whose glyph name is not the name CM's font of
    that family gives the char's code (set6, mathptmx: zptmcm7y's \\pm was named T1's ring, \\times circumflex, as a
    virtual font's codes were read as T1). A grown delimiter or a display operator is another code: not compared"""
    bad = 0
    for g in glyphs:
        if g["mode"] != "math": continue
        mc = L.mathchar(g["tex"], L.FAMILY_OF_ALPHABET.get(g["cmd"]))
        fam = FAMILY_OF.get(g["font"].rstrip("0123456789"))
        if mc is None or fam is None or mc[1] != fam: continue
        prog, names = ol._font(CM_OF_FAMILY[fam])
        name = (lambda c: names[c] if names else prog.encoding.get(c))
        lig = {name(a[2]) for _, a in L._tfm(CM_OF_FAMILY[fam], 655360).lig_kern(mc[2]) if a[0] == "lig"}
        bad += g["name"] != name(mc[2]) and g["name"] not in lig    # §753: \\mathit{diff}'s ff is f's ligature
    return bad


def checks(glyphs, rules, lines, clean, geo, k):
    """always-on guards, run on every page (coordinator 2026-12-27: a class of error stays visible): owned ink
    pixels against the clean page's ink, and glyphs whose advance (TFM) box leaves its column's box, a gutter or
    page-foot crossing, and lines with no glyph (set3 p0082: an indented line no token fitted). The advance box, not
    the ink: layout places it exactly, while ink overhangs by the font's
    design (an f's hook at a justified line's end: 1.3 px at 175 dpi, synth set3 seed 300011). 0.01 px slack. An
    accent's advance is not layout either (§738 sets it in a box of width 0; a \\hat over v overhangs 0.5 px, glyphs
    seed 600019), so accents are skipped and their base is checked.
    -> counts; build() refuses a page where one is not zero"""
    ink = sum(1 for c in clean if c <= 127)
    owned = sum(x["ink_px_count"] for x in glyphs + rules)
    out, eps = 0, 0.01
    empty = sum(1 for ln in lines if not ln["glyphs"])
    top, bottom = geo.top * k - 40 * PT * k, (geo.top + geo.height + MAXDEPTH) * k + eps
    for ln in lines:
        lo, hi = geo.left[ln["column"]] * k - eps, (geo.left[ln["column"]] + geo.width) * k + eps
        for g in ln["glyphs"]:
            if glyphs[g]["tex"] in L.ACCENTS: continue        # set in a box of width 0 (§738); its base is checked
            b = glyphs[g]["adv_px"]
            out += b[0] < lo or b[2] > hi or b[1] < top or b[3] > bottom
    return {"ink_px": ink, "owned_px": owned, "ink_unowned": ink - owned, "outside_column": out, "empty_lines": empty}


#: --text: the T1 text font; times is \\usepackage{times} (Times text, CM maths), version 2's first Times step
TEXTS = {"cm": ("ecrm1000", "cm"), "times": ("ptmr8t", "cm"), "mathptmx": ("ptmr8t", "mathptmx")}


def build(seed, dpi, ol, model="printscan1", columns=1, mix="prose", text="cm", faces=False, pg=None):
    """G4: one page from its seed, in memory: (truth, width, height, clean bytes, scan bytes, owner array). pg: a page
    already composed (tools/synthfixture.py's fixed pages) instead of the seed's"""
    r = random.Random(seed)
    r.faces = faces                                  # synthtext's \\mathbf \\mathit \\textit \\emph \\textbf (off: no draw)
    lang = "de" if r.random() < 0.3 else "en"
    paper, noise, _ = MODELS[model]
    geo = Geo(paper, columns)
    pg = compose(r, lang, geo, mix, *TEXTS[text]) if pg is None else pg
    glyphs, rules, gp, rp = place(pg, ol, geo)
    finish(pg, glyphs, rules)
    w, h = int(geo.pw * ol.k + 0.999), int(geo.ph * ol.k + 0.999)
    cov = A.coverage([p for e in gp + rp for p in e], w, h)
    clean = A.scan(cov, w, h, 1, CLEAN)
    own, inkn, shared = owners(gp + rp, clean, w, h)
    for k, g in enumerate(glyphs): g["ink_px_count"], g["shared_px_count"] = inkn[k], shared[k]
    for r_, ru in enumerate(rules): ru["ink_px_count"], ru["shared_px_count"] = inkn[len(glyphs) + r_], shared[len(glyphs) + r_]
    chk = checks(glyphs, rules, pg.lines, clean, geo, ol.k)
    chk["misnamed"] = misnamed(glyphs, ol)
    if chk["ink_unowned"] or chk["outside_column"] or chk["empty_lines"] or chk["misnamed"]:
        raise ValueError("synth page %d breaks an always-on check: %r" % (seed, chk))
    truth = {"page": {"format": "synth1", "dpi": dpi, "width_px": w, "height_px": h, "lang": lang,
                      "frame": {"origin": "top-left", "y": "down", "box": "[x0,y0,x1,y1]", "unit": "px",
                                "pixel": "pixel (i,j) covers [i,i+1)x[j,j+1)"},
                      "paper": paper, "columns": columns, "mix": mix, "text": text, "faces": faces, "renderer": A.route(), "checks": chk, "source": ST.SOURCE, "seed": seed, "noise": dict(noise, seed=seed),
                      "owner": {"file": "owner.pgm", "values": "glyph k: k+1; rule r: G+1+r; 0 paper",
                                "rule": OWNER_RULE},
                      "limits": "text EC or Times, maths CM or mathptmx, faces with --faces; no \\sqrt \\mathbb \\boldsymbol; "
                                "\\left only as cases' brace; char accents only"},
             "glyphs": glyphs, "rules": rules, "lines": pg.lines, "formulas": pg.formulas}
    return truth, w, h, clean, A.scan(cov, w, h, seed, noise), own


def write(outdir, page):
    """the page's four files: clean.pgm, scan.pgm, owner.pgm (16 bit, big-endian as PGM requires), truth.json"""
    truth, w, h, clean, scanned, own = page
    os.makedirs(outdir, exist_ok=True)
    _pgm(os.path.join(outdir, "clean.pgm"), w, h, clean)
    _pgm(os.path.join(outdir, "scan.pgm"), w, h, scanned)
    own = own[:]
    if sys.byteorder == "little": own.byteswap()
    _pgm(os.path.join(outdir, "owner.pgm"), w, h, own.tobytes(), 65535)
    with open(os.path.join(outdir, "truth.json"), "w", encoding="utf-8") as fh:
        json.dump(truth, fh, ensure_ascii=False)


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="python3 -m inkdrill.synth", description="synthetic scan pages with truth")
    ap.add_argument("outdir"); ap.add_argument("--pages", type=int, default=1)
    ap.add_argument("--seed", type=int, default=1); ap.add_argument("--dpi", type=int)
    ap.add_argument("--model", choices=sorted(MODELS), default="printscan1",
                    help="noise model; ibm1: A4, fitted to ibm50 at 175 dpi (its dpi unless --dpi is given)")
    ap.add_argument("--columns", type=int, choices=(1, 2), default=1)
    ap.add_argument("--mix", choices=sorted(MIXES), default="prose",
                    help="prose (version 1's), blocks (aligned, multline, cases; most numbered) or glyphs (the "
                         "confusable pairs 1/i/l, tilde/bar, >=/2, upright/italic d e i p in inline and displays)")
    ap.add_argument("--faces", action="store_true",
                    help="bold and italic: \\textbf \\textit \\emph words, \\mathbf \\mathit symbols (synthtext.FACE_SHARE)")
    ap.add_argument("--text", choices=sorted(TEXTS), default="cm",
                    help="fonts: cm (EC text, CM maths), times (\\usepackage{times}: Times text, CM maths) or "
                         "mathptmx (Times text and maths)")
    a = ap.parse_args(argv)
    dpi = a.dpi or MODELS[a.model][2]
    ol = Outlines(dpi)
    for i in range(a.pages):
        page = build(a.seed * 100003 + i, dpi, ol, a.model, a.columns, a.mix, a.text, a.faces)
        write(os.path.join(a.outdir, "p%04d" % (i + 1)), page)
        t = page[0]
        c = t["page"]["checks"]
        print("p%04d glyphs %d formulas %d lines %d ink %d owned %d outside_column %d empty_lines %d" % (
            i + 1, len(t["glyphs"]), len(t["formulas"]), len(t["lines"]), c["ink_px"], c["owned_px"],
            c["outside_column"], c["empty_lines"]), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
