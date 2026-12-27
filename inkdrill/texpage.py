"""texpage.py -- a reading line's page as the scan judge's group document ships it: the line set by texline, placed
as LaTeX's standalone class (multi=pline, border=2pt, varwidth) and judge.compile_group's preamble place it.

The layout around the line is TeX's own procedures applied to constants of that document: a paragraph line at its
natural width (varwidth: hsize = the widest line; one line here), \\\\vcenter in maths (tex.web §736, standalone's
varwidth box), the 2 pt border, the page box and its \\\\special{papersize}. Every constant below was read from TeX's
\\\\tracingoutput of the scan judge's own documents and is held there by tests/test_texpage.py.

G1  page(src) is the box TeX ships for the line src (text with inline maths, or one display \\[ \\] alone: varwidth's
    empty lines around it, interline glue §679, \\belowdisplayshortskip): the same boxes, dimensions
    in sp, chars, kerns, glue widths, rules and colour whatsits in the same order. Penalties and the zero-height
    vertical glue LaTeX leaves in varwidth's box move nothing and are not emitted
G2  the page size is the line's natural width + 4 pt by its height + depth + 4 pt, the line's \\\\vcenter on the
    maths axis (2.5 pt, cmsy10)
G3  a line texline refuses raises texmath.Unsupported; this module adds no refusal of its own
"""
from __future__ import annotations

from . import latexmath as L
from . import texline as TL
from . import texmath as X
from .texmath import Box, Glue, Kern, Whatsit, half, hpack, vpack

PT = 65536
HSIZE = 345 * PT                  # the output routine's \hsize (\textwidth of the standalone class)
BORDER = 2 * PT


def print_scaled(s: int) -> str:
    """tex.web §103: a dimension in sp as TeX prints it (the shortest decimal that reads back to s)"""
    out = "-" if s < 0 else ""
    s = abs(s)
    out += str(s // PT)
    s = 10 * (s % PT) + 5
    out += "."
    delta = 10
    while True:
        if delta > PT: s = s + 0o100000 - 50000                       # round the last digit
        out += str(s // PT)
        s = 10 * (s % PT); delta *= 10
        if s <= delta: break
    return out


def line_box(hl: list) -> Box:
    """varwidth's line: the paragraph's single line at its natural width (§816: a final glue becomes the penalty)"""
    if hl and isinstance(hl[-1], Glue): hl = hl[:-1]
    return hpack([Kern(0), Box("h"), *hl, Whatsit("\\penalty 10000"), Glue(0, PT, 1), Glue(0), Kern(0)])


BASELINE, LINESKIP = 12 * PT, PT                               # \fontsize{10}{12}; LaTeX's \lineskip, \lineskiplimit 0
BELOW = Glue(6 * PT, 3 * PT, 0, 3 * PT, 0)                         # \belowdisplayshortskip at 10 pt
PAR_END = [Whatsit("\\penalty 10000"), Glue(0, PT, 1), Glue(0), Kern(0)]


def interline(prev_depth: int, h: int) -> Glue:
    """§679 append_to_vlist: baselineskip less the depths, or lineskip below lineskiplimit (0 pt)"""
    d = BASELINE - prev_depth - h
    return Glue(d) if d >= 0 else Glue(LINESKIP)


def display_lines(body: str) -> list:
    """a display alone on its line: varwidth's empty first line, the display row (e-TeX's app_display at the
    formula's natural width: kern 0, the formula's list, kern 0), the short skip below, the empty last line"""
    f = [Whatsit(TL.INKON)] + X.Setter(L.fonts()).mlist_to_hlist(L.parse(L.tokens(body)), X.D, False)
    row = hpack([Kern(0), *f, Kern(0)])
    w = row.w
    first = hpack([Kern(0), Box("h"), *PAR_END], w)
    last = hpack([Kern(0), Whatsit(TL.INKOFF), *PAR_END], w)          # judge.MATHMARK's \aftergroup\inkoff
    return [first, interline(first.d, row.h), row, BELOW, interline(row.d, last.h), last]


def page(src: str) -> Box:
    """the shipped page of one line (G1): text with inline maths, or one display alone"""
    s = src.strip()
    if s.startswith("\\[") and s.endswith("\\]"): lines = display_lines(s[2:-2])
    elif "\\[" in s or "\\]" in s: raise X.Unsupported("display with text")
    else: lines = [line_box(TL.hlist(src.lstrip()))]                 # blanks before the paragraph: vertical mode
    v = vpack([Whatsit(TL.INKOFF), *lines])                           # \inkoff runs before the paragraph
    delta = v.h + v.d                                                  # §736 make_vcenter, cmsy10's axis
    v.h = L.fonts().sy(0, 22) + half(delta); v.d = delta - v.h
    framed = hpack([Whatsit("\\mathon"), Whatsit(TL.INKON), v, Whatsit("\\mathoff"), Whatsit(TL.INKOFF)])
    framed.h += BORDER; framed.d += BORDER; framed.shift = -framed.d
    w = framed.w + 2 * BORDER
    row = hpack([hpack([Glue(BORDER), framed, Glue(BORDER)]), Whatsit("\\penalty 10000"), Glue(0, PT, 1), Glue(0)])
    h = row.h
    body = vpack([Whatsit("\\special{papersize=%spt,%spt}" % (print_scaled(w), print_scaled(h))), Glue(0), row,
                  Glue(0, PT, 1), Glue(0, 7, 1)])
    body.h, body.d = h, 0                                              # the output box is set to the page's height
    empty = lambda: hpack([hpack([], HSIZE)], HSIZE)
    head = vpack([Glue(0, PT, 1), empty()])
    mid = vpack([head, Glue(0), Glue(0), body, Glue(0), empty()])          # as wide as the wider of 345 pt and the page
    return vpack([Glue(0), mid])
