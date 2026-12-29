#!/usr/bin/env python3
"""groupset.py -- groupset1: display groups for a reader's display join (pdfreader's sd_proseless over-merge,
coordinator 2026-12-29), set by pdflatex in Computer Modern, truth from TeX's shipped box as faceset's. ALGORITHM.md
has the five lines.

    python3 tools/groupset.py OUTDIR N [FIRST_SEED]     # OUTDIR/pNNNN/{born.pdf,born.tex,truth.json,scan.pgm,...}

Page kinds, in turn: proseless (displays and groups with no prose; lap-centred '=' against plain displays),
catalogue (name and number rows without rules, two or three columns, no '='), continued (continued and mixed align
groups in prose), derivation (German; a short prose row between the steps).

G1  content is this file's and synthtext's (invented); no library, board, heldout or ibm50 text
G2  every row of a group carries a \\special gs:K.R in its first cell; the truth's rows are the shipped box's lines
    holding one, so a row is what TeX set as one line. A line with two markers, a numbered row whose line ends in
    no tag, or a group with some rows on page 1 and some later refuse the page
G3  a group's kind is decided by its source: single (one row), aligned (independent relations sharing one column),
    continued (one relation column, later rows without a left side), mixed (a continued group with rows holding no
    relation), list (two text columns), table (three text columns)
G4  whether two adjacent groups' relations line up is measured: the ink centre x of each group's first relation
    glyph (RELNAMES), equal within LINE_UP_PX; two groups are adjacent when no prose line lies between them
G5  the source operators and delimiters of every maths group are found as glyphs (faceset's count guard); faceset's
    ink and Ghostscript checks hold on every page
G6  only the first page is kept: a group set on a later page is not in the truth
"""
from __future__ import annotations

import os
import random
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import faceset as F                      # noqa: E402
from inkdrill import aarender as A      # noqa: E402
from inkdrill import pdfwrite as W      # noqa: E402
from inkdrill import synth as S         # noqa: E402
from inkdrill import synthtext as ST    # noqa: E402

FACE = "cm"
PRE = F.BASE + r"\usepackage{mathtools}"
KINDS = ("proseless", "catalogue", "continued", "derivation")
#: short German prose rows between derivation steps (invented)
DE_ROWS = ("Und daher folgt", "Woraus sich ergibt", "Somit gilt", "Wir setzen ein und erhalten", "Also folgt",
           "Hieraus folgt", "Es ergibt sich", "Damit erhalten wir")
#: the CM glyph names of the relations set here (cmr10 equal; cmsy10 lessequal, greaterequal, approxequal)
RELNAMES = ("equal", "lessequal", "greaterequal", "approxequal")
RELS = ("=", "=", "\\le", "\\approx", "\\ge")
LINE_UP_PX = 1.0
MARK = re.compile(r"^gs:(\d+)\.(\d+)$")
HEAD = ("\\pagestyle{empty}\n\\begin{document}\\showboxdepth=10000 \\showboxbreadth=1000000 \\tracingoutput=1 "
        "\\tracingonline=0 \\typeout{FSPAPER=\\the\\paperwidth,\\the\\paperheight}\n")


# ---------------------------------------------------------------- groups

def _side(r):
    return ST.expr(r, 1, r.randint(1, 2))


def _rhs(r):
    """a right side: an expression, or one of faceset's delimited or operator pieces"""
    x = r.random()
    if x < 0.5: return _side(r)
    if x < 0.75: return F._delim(r)[0]
    return F._op(r)[0]


def group(r, kind, lang="en"):
    """{group, rows: [{cells, numbered}]}; cells are the row's alignment cells (one cell for single)"""
    if kind in ("single", "lap"):
        rel = "=" if kind == "lap" else r.choice(RELS)
        return {"group": "single", "lap": kind == "lap", "rows": [{"cells": [_side(r), rel, _rhs(r)],
                                                                   "numbered": r.random() < 0.6}]}
    num = r.random() < 0.6
    rows = []
    if kind == "aligned":
        for _ in range(r.randint(2, 3)):
            rows.append({"cells": [_side(r), r.choice(RELS) + " " + _rhs(r)]})
    elif kind in ("continued", "mixed"):
        rows.append({"cells": [_side(r), "= " + _rhs(r)]})
        for _ in range(r.randint(2, 3)):
            rows.append({"cells": ["", r.choice(RELS) + " " + _rhs(r)]})
        if kind == "mixed":
            for _ in range(r.randint(1, 2)):
                rows.insert(r.randint(1, len(rows)), {"cells": ["", "\\quad " + r.choice(ST.BIN) + " " + _rhs(r)]})
    else:
        ncol = 2 if kind == "list" else 3
        for _ in range(r.randint(3, 6)):
            name = " ".join(ST.words(r, lang, r.randint(1, 2)))
            cells = [name[:1].upper() + name[1:]]
            for _ in range(ncol - 1):
                a, b = r.randint(1, 999), r.randint(0, 99)
                cells.append(r.choice(("%d" % a, "%d,%02d" % (a, b) if lang == "de" else "%d.%02d" % (a, b))))
            rows.append({"cells": cells})
        num = False
    for row in rows: row["numbered"] = num and r.random() < 0.7
    return {"group": kind, "lap": False, "rows": rows}


def row_latex(g, row):
    """the truth's LaTeX of one row: what a reader should write (no markers, no laps)"""
    c = row["cells"]
    if g["group"] == "single": return "%s %s %s" % tuple(c)
    if g["group"] in ("list", "table"): return " & ".join(c)
    return ("%s &%s" % (c[0], c[1])).strip()


def group_source(k, g):
    """the group's LaTeX with a marker in every row's first cell (G2)"""
    mk = "\\special{gs:%d.%d}"
    rows = g["rows"]
    if g["group"] == "single":
        L, rel, R = rows[0]["cells"]
        body = ("\\mathllap{%s} = \\mathrlap{%s}" % (L, R)) if g["lap"] else "%s %s %s" % (L, rel, R)
        env = "equation" if rows[0]["numbered"] else "equation*"
        return "\\begin{%s}%s%s\\end{%s}" % (env, mk % (k, 0), body, env)
    if g["group"] in ("list", "table"):
        pre = "#\\hfil\\tabskip=2em&" + "\\hfil#\\tabskip=2em&" * (len(rows[0]["cells"]) - 2) + \
              "\\hfil#\\tabskip=0pt plus 1fil"
        body = "".join(mk % (k, i) + "&".join(row["cells"]) + "\\cr\n" for i, row in enumerate(rows))
        return "\\par\\smallskip\\vbox{\\tabskip=0pt plus 1fil\\halign to\\hsize{%s\\cr\n%s}}\\smallskip\\par" % (pre, body)
    env = "align" if any(row["numbered"] for row in rows) else "align*"
    out = []
    for i, row in enumerate(rows):
        tail = "" if row["numbered"] or env == "align*" else "\\nonumber"
        out.append(mk % (k, i) + "%s&%s%s" % (row["cells"][0], row["cells"][1], tail))
    return "\\begin{%s}%s\\end{%s}" % (env, " \\\\\n".join(out), env)


# ---------------------------------------------------------------- pages

def _prose(r, lang, lo, hi):
    par = " ".join(ST.tokens(r, lang, r.randint(lo, hi), start=True))
    return par if par.endswith(".") else par.rstrip(",;:") + "."


def _plan(r, kind):
    """[(item, lang)] in page order: an item is a group kind, 'prose' or a German row; more than a page holds (G6)"""
    if kind == "proseless":
        return [(r.choice(("lap", "lap", "lap", "single", "single", "aligned", "mixed")), "en") for _ in range(22)]
    if kind == "catalogue":
        lang = r.choice(("en", "de"))
        out = [("prose", lang)]
        for _ in range(9):
            out.append((r.choice(("list", "table")), lang))
            if r.random() < 0.5: out.append(("prose1", lang))
        return out
    if kind == "continued":
        out = [("prose", "en")]
        for _ in range(9):
            out.append((r.choice(("continued", "continued", "mixed", "single")), "en"))
            if r.random() < 0.7: out.append(("prose", "en"))
        return out
    out = [("prose", "de")]
    for _ in range(20):
        out.append((r.choice(("single", "single", "lap", "continued")), "de"))
        if r.random() < 0.8: out.append(("derow", "de"))
    return out


def page_source(r, kind):
    """(LaTeX, groups in marker order, language)"""
    body, groups = [], []
    plan = _plan(r, kind)
    lang = plan[0][1]
    for item, ilang in plan:
        if item == "prose": body.append("\n\n" + _prose(r, ilang, 15, 35) + "\n")
        elif item == "prose1": body.append("\n\n" + _prose(r, ilang, 4, 8) + "\n")
        elif item == "derow": body.append("\n\n\\noindent %s:\n" % r.choice(DE_ROWS))
        else:
            g = group(r, item, ilang)
            body.append(group_source(len(groups), g))
            groups.append(g)
    return PRE + HEAD + "".join(body) + "\n\\end{document}\n", groups, lang


# ---------------------------------------------------------------- truth

def marker(box):
    """G2: the line's (group, row), None, or a refusal when it holds two"""
    found = []

    def walk(n):
        if n.kind == "special":
            m = MARK.match(n.text)
            if m: found.append((int(m.group(1)), int(m.group(2))))
        for c in n.children: walk(c)
    walk(box)
    if len(found) > 1: raise ValueError("one line holds the rows %r" % found)
    return found[0] if found else None


def _relation_x(glyphs, idx):
    for i in idx:
        g = glyphs[i]
        if g["name"] in RELNAMES and g["role"] != "number" and g["ink_px"]:
            return (g["ink_px"][0] + g["ink_px"][2]) / 2.0
    return None


def _rows(groups, glyphs, lines):
    """per kept group, its rows' truth; refuses a group split across pages (G2, G6)"""
    out = []
    for k, g in enumerate(groups):
        found = {ln["row"]: i for i, ln in enumerate(lines) if ln["formula"] == k}
        if not found: continue
        if len(found) != len(g["rows"]): raise ValueError("group %d: rows %r of %d set on page 1" % (k, sorted(found), len(g["rows"])))
        rows = []
        for ri, row in enumerate(g["rows"]):
            li = found[ri]
            own = [i for i in lines[li]["glyphs"] if glyphs[i]["formula"] == k]
            num = [i for i in lines[li]["glyphs"] if glyphs[i]["role"] == "number"]
            rows.append({"latex": row_latex(g, row), "line": li, "glyphs": own,
                         "box_px": S._union([glyphs[i]["ink_px"] for i in own]),
                         "number": {"glyphs": num, "text": "".join(glyphs[i]["label"] for i in num)} if num else None,
                         "relation_px": _relation_x(glyphs, own)})
        out.append((k, g, rows))
    return out


def truth_of(root, ol, groups):
    """glyphs, rules, lines, formulas (one per group) and the polygons, in px"""
    glyphs, rules, lines, polys, rpolys = [], [], [], [], []
    for li, (box, h, v, mk, ops) in enumerate(F.page_glyphs(root, ol, marker)):
        first, rfirst = len(glyphs), len(rules)
        F.line_ops(FACE, li, mk[0] if mk else None, ops, ol, glyphs, rules, polys, rpolys)
        gl = glyphs[first:]
        if mk is not None and groups[mk[0]]["rows"][mk[1]]["numbered"]:
            if not gl or gl[-1]["name"] != "parenright": raise ValueError("row %r: its tag is not on its line" % (mk,))
            for i in F._number_glyphs(gl): gl[i]["role"] = "number"; gl[i]["formula"] = None
        lines.append({"box_px": S._union([g["ink_px"] for g in gl] + [r["box_px"] for r in rules[rfirst:]]),
                      "baseline_px": (v + F.ORIGIN) * ol.k, "glyphs": list(range(first, len(glyphs))),
                      "rules": list(range(rfirst, len(rules))), "formula": mk[0] if mk else None,
                      "row": mk[1] if mk else None, "column": 0})
    formulas = []
    for k, g, rows in _rows(groups, glyphs, lines):
        gl = [i for r in rows for i in r["glyphs"]]
        latex = " \\\\ ".join(r["latex"] for r in rows)
        if g["group"] not in ("list", "table"): F.count_guard({"latex": latex}, [glyphs[i] for i in gl])
        formulas.append({"kind": "display", "group": g["group"], "lap": g["lap"], "marker": k, "latex": latex,
                         "rows": rows, "lines": [r["line"] for r in rows], "glyphs": gl,
                         "box_px": S._union([glyphs[i]["ink_px"] for i in gl]),
                         "number": rows[0]["number"] if len(rows) == 1 else None,
                         "relation_px": rows[0]["relation_px"]})
    adjacent(formulas, lines)
    return glyphs, rules, lines, formulas, polys, rpolys


def adjacent(formulas, lines):
    """G4: each group's previous group when no prose line lies between them, the relations' x distance, lines_up"""
    prev = None
    for f in formulas:
        f["after"], f["relation_dx_px"], f["lines_up"] = None, None, None
        if prev is not None:
            between = range(max(prev["lines"]) + 1, min(f["lines"]))
            if all(lines[i]["formula"] is not None for i in between):
                f["after"] = prev["marker"]
                if f["relation_px"] is not None and prev["relation_px"] is not None:
                    f["relation_dx_px"] = abs(f["relation_px"] - prev["relation_px"])
                    f["lines_up"] = f["relation_dx_px"] <= LINE_UP_PX
        prev = f


# ---------------------------------------------------------------- pages and the set

def build(kind, seed, d, cache):
    """one page: born.pdf by pdflatex, truth from its shipped box, clean/scan/owner from the outlines"""
    r = random.Random(seed); r.faces = False
    tex, groups, lang = page_source(r, kind)
    log = F.pdflatex(d, "born", tex)
    pw, ph = (W.sp(x) for x in re.search(r"FSPAPER=([\d.]+)pt,([\d.]+)pt", log).groups())
    loaded, roots = W.read_log(os.path.join(d, "born.log"))
    root = roots[0]
    W.resolve_fonts(root, F.font_idents(d, FACE, F._chars(root, set()), cache, PRE))
    ol = S.Outlines(F.DPI)
    glyphs, rules, lines, formulas, gp, rp = truth_of(root, ol, groups)
    w, h, cov, clean, own, chk = F.render(d, pw, ph, ol, glyphs, rules, lines, gp, rp)
    chk.update(pages_set=len(roots), groups_kept=len(formulas))
    if chk["ink_unowned"] or chk["gs_line_px"] > F.GS_LINE_LIMIT or chk["gs_role_px"] > F.GS_ROLE_LIMIT:
        raise ValueError("%s seed %d breaks a check: %r" % (kind, seed, chk))
    noise = S.MODELS[F.MODEL][1]
    truth = {"page": {"format": "groupset1", "dpi": F.DPI, "width_px": w, "height_px": h, "lang": lang,
                      "face": FACE, "kind": kind, "preamble": PRE, "seed": seed, "model": F.MODEL,
                      "noise": dict(noise, seed=seed),
                      "frame": {"origin": "top-left", "y": "down", "box": "[x0,y0,x1,y1]", "unit": "px",
                                "pixel": "pixel (i,j) covers [i,i+1)x[j,j+1)"},
                      "owner": {"file": "owner.pgm", "values": "glyph k: k+1; rule r: G+1+r; 0 paper"},
                      "source": ST.SOURCE, "born": "born.pdf (pdflatex, page 1 only)", "checks": chk,
                      "groups": "single, aligned, continued, mixed, list, table (G3); lines_up measured (G4)",
                      "limits": "inline maths is not marked; prose rows are lines with formula null"},
             "glyphs": glyphs, "rules": rules, "lines": lines, "formulas": formulas}
    return truth, w, h, clean, A.scan(cov, w, h, seed, noise), own


TRIES = 5


def make_set(out, n, first, log=sys.stdout):
    """n pages, kinds in turn; a refused seed is logged and the next is tried (seed + 1000), at most TRIES"""
    cache = {}
    for i in range(n):
        kind, d = KINDS[i % len(KINDS)], os.path.join(out, "p%04d" % (i + 1))
        os.makedirs(d, exist_ok=True)
        for t in range(TRIES):
            seed = first + i + 1000 * t
            try:
                page = build(kind, seed, d, cache)
            except ValueError as e:
                print("refused %s seed %d: %s" % (kind, seed, str(e)[:200]), file=log, flush=True)
                continue
            S.write(d, page)
            break
        else:
            raise ValueError("%s: no seed of %d passes" % (d, TRIES))
        for x in ("born.log", "born.aux", "fonts.tex", "fonts.log", "fonts.aux", "fonts.pdf"):
            if os.path.exists(os.path.join(d, x)): os.remove(os.path.join(d, x))
        print(kind, d, seed, flush=True, file=log)


def main(argv=None):
    a = sys.argv[1:] if argv is None else argv
    if len(a) not in (2, 3):
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    make_set(a[0], int(a[1]), int(a[2]) if len(a) == 3 else 950001)
    return 0


if __name__ == "__main__":
    sys.exit(main())
