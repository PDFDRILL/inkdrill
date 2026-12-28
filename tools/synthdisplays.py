#!/usr/bin/env python3
"""synthdisplays.py -- synth sets of matrix and stacked displays with exact truth, for a reader's display-box join
(glyphdrill3-d0, 2026-12-28: the geometric guard the coordinator set on gd3 e89d72c). ALGORITHM.md has the five lines.

    python3 tools/synthdisplays.py OUTDIR matrix|stacked N [FIRST_SEED]   # OUTDIR/pNNNN/{truth.json,scan.pgm,...}

G1  a page is synth's: the seed draws the language as synth.build does, then paragraphs of 2-4 synth text lines
    (synth._line) and a display group after each, until the column is full; synth.build writes truth and scan
    (model ibm1, 175 dpi, as set4) and holds its always-on checks
G2  matrix: synthfixture's matrix item (pmatrix or bmatrix, 2-5 rows of 2-4 cells, a cell a fraction 30 %), led by
    a formula 40 %, a rest after ", \\quad" 30 %, numbered 60 %
G3  stacked: two numbered one-row displays with no line between, the second led by a big operator with limits or
    by \\biggl( \\biggr); the skip between them drawn from GAPS; one group in four is the control instead, a 2-row
    aligned display numbered once
G4  a group wider than the column is drawn again, TRIES times, then left out
"""
from __future__ import annotations

import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from inkdrill import synth as S         # noqa: E402
from inkdrill import synthtext as ST    # noqa: E402
import synthfixture as F                # noqa: E402

GAPS, TRIES, DPI, MODEL = (10, 7, 4, 2, 0), 6, 175, "ibm1"
SEEDS = {"matrix": 700001, "stacked": 800001}


def _cell(r):
    return "\\frac{%s}{%s}" % (ST.atom(r), ST.atom(r)) if r.random() < 0.3 else ST.atom(r)


def matrix_item(r, number):
    """G2"""
    nr, nc = r.randint(2, 5), r.randint(2, 4)
    rows = [[_cell(r) for _ in range(nc)] for _ in range(nr)]
    k = r.random()
    lhs = "" if k >= 0.4 else "%s =" % ST.atom(r) if k < 0.2 else "%s \\to %s(%s)" % (
        r.choice("GHFT"), r.choice("fgh"), r.choice("xyz"))
    rest = "%s \\in %s" % (ST.atom(r), r.choice("UVWX")) if r.random() < 0.3 else ""
    return ("matrix", lhs, rows, rest, r.choice((F.PAREN, F.BRACKET)), number if r.random() < 0.6 else None)


def _second(r, number):
    """G3: the lower display, whose limits or delimiters reach up toward the first"""
    if r.random() < 0.5:
        op, i = r.choice(("\\sum", "\\sum", "\\prod", "\\bigcup")), r.choice(ST.INDEX)
        return ("display", "%s %s %s_{%s=1}^{n} %s" % (ST.atom(r), r.choice(ST.REL[:6]), op, i, ST.expr(r, 1, 2)),
                number)
    rest = "%s %s" % (r.choice(ST.BIN), ST.term(r, 1)) if r.random() < 0.5 else ""
    return ("bigg", "%s =" % ST.atom(r), ST.expr(r, 1, 3), rest, r.choice((F.PAREN, F.BRACKET)), number)


def stacked_items(r, number):
    """G3 -> (items, numbers used)"""
    if r.random() < 0.25:
        return [("aligned", ST.aligned(r)[:2], number)], 1
    first = ("display", ST.relation(r, 3), number)
    return [first, ("gap", r.choice(GAPS)), _second(r, number + 1)], 2


def _group(pg, items, width):
    """the items as one group (placed all or none), the gap applied; None when one is overfull"""
    out, gap = [], None
    for it in items:
        if it[0] == "gap": gap = it[1]; continue
        g = F.group_of(pg, it, width)
        if g is None: return None
        out += F.regap(g, gap) if gap is not None else g
        gap = None
    return out


def compose(r, lang, kind, geo):
    """G1"""
    pg, col, num = S.Page(), S.Column(0), r.randint(1, 30)
    while True:
        nl, src = r.randint(2, 4), ""
        for k in range(nl):
            got = S._line(pg, r, lang, k == 0, k == nl - 1, k == 0 or src.endswith("."), geo.width)
            if got is None: continue
            src, b, ids = got
            if not col.place(pg, [("line", b, src, ids, 0)], geo.height): return pg
        for _ in range(TRIES):                                  # G4
            if kind == "matrix":
                it = matrix_item(r, num)
                items, used = [it], int(it[-1] is not None)
            else:
                items, used = stacked_items(r, num)
            group = _group(pg, items, geo.width)
            if group is not None: break
        else:
            continue
        if not col.place(pg, group, geo.height): return pg
        num += used


def page(kind, seed, ol):
    r = random.Random(seed)
    r.faces = False
    lang = "de" if r.random() < 0.3 else "en"                 # G1: the draw synth.build makes
    pg = compose(r, lang, kind, S.Geo(S.MODELS[MODEL][0]))
    return S.build(seed, DPI, ol, model=MODEL, mix="displays:" + kind, pg=pg)


def main(argv):
    if len(argv) < 4 or argv[2] not in SEEDS:
        sys.stderr.write("usage: synthdisplays.py OUTDIR matrix|stacked N [FIRST_SEED]\n")
        return 2
    out, kind, n = argv[1], argv[2], int(argv[3])
    first = int(argv[4]) if len(argv) > 4 else SEEDS[kind]
    ol = S.Outlines(DPI)
    for i in range(n):
        p = page(kind, first + i, ol)
        S.write(os.path.join(out, "p%04d" % (i + 1)), p)
        t = p[0]
        d = [f for f in t["formulas"] if f["kind"] == "display"]
        print("p%04d seed %d displays %d numbered %d glyphs %d" % (
            i + 1, first + i, len(d), sum(f["number"] is not None for f in d), len(t["glyphs"])), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
