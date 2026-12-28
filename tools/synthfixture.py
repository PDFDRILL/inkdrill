#!/usr/bin/env python3
"""synthfixture.py -- fixed synth pages for a reader's display fixtures, each with synth's exact truth, its scan and
its born PDF (coordinator 2026-12-28, pdfreader wip/mx-leaf, drillgroup tasks/open/mx-leaf-tests.md, unit U4 and
the tight-sums defect).

    python3 tools/synthfixture.py OUTDIR [NAME ...]    # OUTDIR/NAME/{truth.json,clean.pgm,scan.pgm,owner.pgm,NAME.pdf}

G1  each page is FIXTURES[name]: its text lines and displays in that order, in one column, set by synth's own
    builders (text line, one-row display, aligned block) and its truth written by synth.build (pg given)
G2  a bracketed display ("brackets") is lhs \\left( inner \\right) rest: the delimiters grown to the inner list by
    texmath's left_right (§762) and var_delimiter, as synth grows the cases brace; truth: SYM ( and ) with cmd
    \\left / \\right around the inner list's mexpr
G3  the born PDF is tools/bornsynth.py's from that truth; the text is this file's own (no library or set text)
"""
from __future__ import annotations

import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from inkdrill import latexmath as L     # noqa: E402
from inkdrill import pdfwrite as W      # noqa: E402
from inkdrill import synth as S         # noqa: E402
from inkdrill import texmath as X       # noqa: E402
from inkdrill.texmath import Glue, hpack  # noqa: E402
import bornsynth as B                   # noqa: E402

PT = 65536
PAREN, BRACKET = ((0, 0x28, 3, 0x00), (0, 0x29, 3, 0x01)), ((0, 0x5B, 3, 0x02), (0, 0x5D, 3, 0x03))

T1 = "We take the two sums below as the first case for the reader."
T2 = "The limits above and below each operator belong to it alone."
T3 = "A display with one row stays one row, whatever its limits hold."
T4 = "Here the fraction stands inside brackets that grow with it."
T5 = "The brackets enclose one fraction, which is not a matrix."
T6 = "Small brackets around a display fraction are set as well."
T7 = "The rows below are set with the usual small gap between them."
T8 = "Each limit belongs to the sum it is written under or above."
T9 = "A second block puts the sums on both sides of the relation."

#: name -> [("text", src) | ("display", latex, number) | ("aligned", [(left, right)], number)
#:          | ("brackets", lhs, inner, rest, PAREN | BRACKET, number)]
FIXTURES = {
    # U4 ns_limits: a display sum's limits are no display rows
    "ns-limits": [("text", T1), ("display", "\\sum_{i=1}^{n} a_{i} = \\sum_{k=0}^{m} b_{k}", 1), ("text", T2),
                  ("display", "\\prod_{j=1}^{N} x_{j} \\le \\sum_{j=1}^{N} y_{j}", None), ("text", T3),
                  ("display", "S = \\sum_{i=1}^{n} \\sum_{j=1}^{m} c_{ij}", 2)],
    # U4 bracketed fraction: no matrix columns inside the brackets
    "bracket-frac": [("text", T4), ("brackets", "f =", "\\frac{a+b}{c-d}", "", PAREN, 3), ("text", T5),
                     ("brackets", "", "\\frac{1}{2} + \\frac{x}{y}", "\\le 1", BRACKET, None), ("text", T6),
                     ("display", "g = ( \\frac{p}{q} ) + 1", 4)],
    # the open defect: rows of sums set \\jot apart; each limit goes to its own sum
    "tight-sums": [("text", T7),
                   ("aligned", [("x", "= \\sum_{i=1}^{n} a_{i}"), ("", "= \\sum_{j=1}^{m} b_{j}"),
                                ("", "= \\sum_{k=0}^{p} c_{k}")], 5), ("text", T8),
                   ("aligned", [("\\sum_{i=1}^{n} u_{i}", "= \\sum_{j=0}^{m} v_{j}"),
                                ("", "\\le \\sum_{k=1}^{q} w_{k}")], None), ("text", T9)],
}


def _sym(pg, fm, tok, cmd):
    leaf = L.Leaf(tok, cmd)
    n = S._node("SYM", tok, cmd); n["glyphs"] = []
    pg.reg.leaf[id(leaf)] = (fm, n); pg.reg.keep.append(leaf)
    return leaf, n


def _brackets(pg, lhs, inner, rest, delims, number, width):
    """G2: one display row"""
    o, c = ("(", ")") if delims is PAREN else ("[", "]")
    latex = ("%s \\left%s %s \\right%s %s" % (lhs, o, inner, c, rest)).strip()
    fm = {"kind": "display", "latex": latex, "number": None, "reason": None, "mexpr": None}
    st = X.Setter(L.fonts(pg.math))
    ml_l, ml_i, ml_r = (L.parse(L.tokens(x)) if x else [] for x in (lhs, inner, rest))
    m_l, m_i, m_r = (S._list(m, pg.reg, fm, True) if m else None for m in (ml_l, ml_i, ml_r))
    box = hpack(st.mlist_to_hlist(ml_i, X.D, False))
    size = st.left_right(box.h, box.d, X.D)
    lo, no = _sym(pg, fm, o, "\\left")
    lc, nc = _sym(pg, fm, c, "\\right")
    group = hpack([st.var_delimiter(delims[0], X.D, size, lo), box, st.var_delimiter(delims[1], X.D, size, lc)])
    fb = hpack(st.mlist_to_hlist(list(ml_l) + [X.Noad(X.INNER, ("box", group))] + list(ml_r), X.D, False))
    row = S._node("ROW")
    for m in (m_l, no, m_i, nc, m_r):
        if m is None: continue
        for k in (m["kids"] if m["kind"] == "ROW" else [{"node": m}]): S._kid(row, "item", k["node"])
    fm["mexpr"] = row
    line = [Glue(0, PT, 1), fb, Glue(0, PT, 1)]
    if number is not None: line.append(S._number(fm, number, pg.text))
    return [("display", hpack(line, width), latex, [fm], S.DISPSKIP)]


def compose(items, geo):
    """G1: the page of these items, in one column; raises if one does not fit"""
    pg, col, first = S.Page(), S.Column(0), True
    for it in items:
        if it[0] == "text":
            b, ids = S._text_box(pg, it[1], first, False, geo.width)
            group = [("line", b, it[1], ids, 0)]
        elif it[0] == "display":
            group = S._display_box(pg, it[1], it[2], geo.width)
        elif it[0] == "aligned":
            group = S._block_box(pg, "aligned", it[1], it[2], geo.width)
        else:
            group = _brackets(pg, it[1], it[2], it[3], it[4], it[5], geo.width)
        if group is None or not col.place(pg, group, geo.height): raise ValueError("%r does not fit" % (it,))
        first = it[0] != "text"
    return pg


def make(name, outdir, seed=1, dpi=300):
    ol = S.Outlines(dpi)
    pg = compose(FIXTURES[name], S.Geo())
    page = S.build(seed, dpi, ol, mix="fixture:" + name, pg=pg)
    d = os.path.join(outdir, name)
    S.write(d, page)
    truth = page[0]
    ops, w, h = B.ops_of(truth, B.Codes(dpi))
    W.write([B.Born(ops, w, h)], os.path.join(d, name + ".pdf"))
    return truth


def main(argv):
    if len(argv) < 2:
        sys.stderr.write("usage: synthfixture.py OUTDIR [NAME ...]\n")
        return 2
    for name in argv[2:] or sorted(FIXTURES):
        t = make(name, argv[1])
        print("%s formulas %d (display %d) glyphs %d rules %d" % (
            name, len(t["formulas"]), sum(f["kind"] == "display" for f in t["formulas"]), len(t["glyphs"]),
            len(t["rules"])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
