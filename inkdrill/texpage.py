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
G4  log_text(pages) prints the pages as TeX's \\tracingoutput prints shipped boxes (show_box, §173-198), the fonts'
    first page of judge.HOLD before them, so a reader of pdfTeX's log reads ours: every box, char, kern, glue, rule
    and whatsit of page(src), dimensions in print_scaled, which reads back to the same sp
"""
from __future__ import annotations

from . import latexmath as L
from . import texline as TL
from . import texmath as X
from .texmath import Box, Char, Glue, Kern, Rule, Whatsit, half, hpack, vpack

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


FONT_ID = {"cmr10": "OT1/cmr/m/n/10"}          # the one font LaTeX's format loads itself: not renamed by judge.HOLD
ORDER = ("", "fil", "fill", "filll")


def _ascii(c: int) -> str:
    """§49 print_ASCII as pdfTeX prints a log: ^^ for the controls, the byte itself above 127"""
    if c < 32 or c == 127: return "^^" + chr(c + 64 if c < 64 else c - 64)
    return chr(c)


def _glue(n: Glue) -> str:
    """§189 and §178 print_spec: width, then a non-zero stretch and shrink with their order"""
    out = "\\glue " + print_scaled(n.w)
    if n.st: out += " plus " + print_scaled(n.st) + ORDER[n.sto]
    if n.sh: out += " minus " + print_scaled(n.sh) + ORDER[n.sho]
    return out


def _box(n: Box) -> str:
    """§184: dimensions, a glue set ratio that is not zero (§186), a shift"""
    out = "\\%sbox(%s+%s)x%s" % (n.kind, print_scaled(n.h), print_scaled(n.d), print_scaled(n.w))
    if n.glue and n.glue[2]:
        sign, order, g = n.glue
        out += ", glue set " + ("- " if sign < 0 else "") + print_scaled(int(round(PT * g))) + ORDER[order]
    if n.shift: out += ", shifted " + print_scaled(n.shift)
    return out


def _dim(x) -> str: return "*" if x is None else print_scaled(x)


def _item(n) -> str:
    if isinstance(n, Char): return "\\%s %s" % (FONT_ID.get(n.font.name, "inkf@" + n.font.name), _ascii(n.c))
    if isinstance(n, Glue): return _glue(n)
    if isinstance(n, Kern): return "\\kern" + print_scaled(n.w)
    if isinstance(n, Rule): return "\\rule(%s+%s)x%s" % (_dim(n.h), _dim(n.d), _dim(n.w))
    if isinstance(n, Whatsit): return n.text
    raise TypeError("no printed form for %r" % (n,))


def listing(box: Box) -> list:
    """the box's lines as show_box prints them: one item a line, its depth in leading dots (§182)"""
    out, todo = [], [(0, box)]
    while todo:
        depth, n = todo.pop()
        if isinstance(n, Box):
            out.append("." * depth + _box(n))
            todo.extend((depth + 1, k) for k in reversed(n.list))
        else: out.append("." * depth + _item(n))
    return out


def _chars(box: Box, seen: dict) -> None:
    todo = [box]
    while todo:
        n = todo.pop()
        if isinstance(n, Box): todo.extend(reversed(n.list))
        elif isinstance(n, Char) and n.font.name not in FONT_ID: seen.setdefault(n.font.name, n.font)


def log_text(pages: list) -> str:
    """judge.HOLD's shipped pages: the fonts' page (one glyph of each font the pages use, its first code, in order
    of first use), then the pages, each block as \\tracingoutput writes it"""
    seen = {}
    for p in pages: _chars(p, seen)
    first = hpack([Char(f, f.name, min(f.info)) for f in seen.values()])
    blocks = [first] + pages
    return "".join("Completed box being shipped out [%d]\n%s\n\n" % (k + 1, "\n".join(listing(b)))
                   for k, b in enumerate(blocks))
