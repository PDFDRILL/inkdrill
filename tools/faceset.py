#!/usr/bin/env python3
"""faceset.py -- a synth set in other maths faces (newtx, libertinust1math, Euler, Fourier): display-heavy pages set
by pdflatex itself, with exact truth read from TeX's own shipped box (coordinator 2026-12-29, for gd3's limit-strip
cut: c7 measured on sets 1-6, all CM). ALGORITHM.md has the five lines.

    python3 tools/faceset.py OUTDIR N [FIRST_SEED]          # OUTDIR/<face>/pNNNN/{born.pdf,truth.json,scan.pgm,...}
    python3 tools/faceset.py --hist OUTDIR                  # per face: ink height / median text-line height

G1  a page's content is this file's and synthtext's (invented prose, formulas from its grammar): no library page
G2  the born PDF is pdflatex's; the truth is TeX's shipped box (\\tracingoutput), laid out by pdfwrite's reader, so a
    glyph's place is the one in the PDF; its ink is its own Type 1 outline (type1 -> charstring -> scan). Held per
    page against Ghostscript's render of the born PDF (gs_boxes): every glyph's ink box, at 700 dpi
G3  scan.pgm is that outline coverage through aarender's ibm1 model (set4's, 175 dpi); owner.pgm as synth's
G4  every display carries its own marker (a \\special) and is numbered (equation) 70 %; a line is a display line when
    its box holds a marker. Every big operator and delimiter of a display's source is found as a glyph of that
    line, or the page is refused (count guard)
G5  only the first page is kept: what TeX set on later pages is not in the truth
"""
from __future__ import annotations

import json
import os
import random
import re
import statistics
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from inkdrill import aarender as A      # noqa: E402
from inkdrill import pdfwrite as W      # noqa: E402
from inkdrill import synth as S         # noqa: E402
from inkdrill import synthtext as ST    # noqa: E402
from inkdrill import vf as VF           # noqa: E402

#: G2: gs_boxes at 4 x 175 dpi, a window 2 device px wider than the outline box; the limits (page px) sit above the
#: largest seen on 9 placed pages (line median 0.57, an operator or delimiter 0.75: an extensible's piece, whose
#: window holds its neighbour's overlap); a line set 1 px off reads about 1.0
GS_ZOOM, GS_MARGIN, GS_LINE_LIMIT, GS_ROLE_LIMIT = 4, 2, 0.75, 1.0
DPI, MODEL, ORIGIN, PT = 175, "ibm1", 4736286, 65536           # pdfTeX's \pdfhorigin = \pdfvorigin = 1in
BASE = r"\documentclass[10pt,a4paper]{article}\usepackage[T1]{fontenc}\usepackage{amsmath}"
FACES = {"newtx": r"\usepackage{newtxtext}\usepackage{newtxmath}",
         "libertinus": r"\usepackage{libertinus-type1}\usepackage{libertinust1math}",
         "euler": r"\usepackage{tgpagella}\usepackage{eulervm}",
         "fourier": r"\usepackage{fourier}"}
#: c7's operator list (gd3's limit strip); \\int is set too but not histogrammed
OPS = ("\\sum", "\\prod", "\\bigcup", "\\bigcap", "\\coprod", "\\bigoplus", "\\bigotimes", "\\bigvee", "\\bigwedge")
LIMITS = ("_{%s=1}^{n}", "_{%s=0}^{\\infty}", "_{%s\\in I}", "_{%s}", "_{%s=1}^{N-1}")
DELIMS = (("(", ")"), ("[", "]"), ("\\{", "\\}"))
SIZES = ("\\big", "\\Big", "\\bigg", "\\Bigg")


def _op(r):
    op = r.choice(OPS + ("\\int",))
    if op == "\\int": return "\\int_{0}^{1} %s \\, \\mathrm{d}t" % ST.term(r), 0
    return op + r.choice(LIMITS) % r.choice(ST.INDEX) + " " + ST.term(r), 1


def _delim(r):
    """one delimited piece and its delimiter count: plain, \\left-\\right around a fraction or an operator, \\big..\\Bigg"""
    a, b = r.choice(DELIMS)
    kind = r.choice(("plain", "left", "left", "sized", "leftop"))
    if kind == "plain": return "%s %s %s" % (a, ST.expr(r, 1, 2), b), 0, 2
    if kind == "sized":
        z = r.choice(SIZES)
        return "%sl%s %s %sr%s" % (z, a, ST.expr(r, 1, 2), z, b), 0, 2
    if kind == "left": return "\\left%s \\frac{%s}{%s} \\right%s" % (a, ST.expr(r, 1, 2), ST.term(r), b), 0, 2
    body, n = _op(r)
    return "\\left%s %s \\right%s" % (a, body, b), n, 2


def display(r):
    """(latex, big operators, delimiters): a relation whose right side has 1-2 pieces, an operator or a delimiter"""
    lhs = r.choice((ST.atom(r), "%s(%s)" % (r.choice("fghFG"), r.choice("xyzt"))))
    parts, ops, dl = [], 0, 0
    for _ in range(r.randint(1, 2)):
        s, o, d = _delim(r) if r.random() < 0.5 else _op(r) + (0,)
        parts.append(s); ops += o; dl += d
    return "%s %s %s" % (lhs, r.choice(("=", "=", "\\le", "\\approx")), (" " + r.choice(ST.BIN) + " ").join(parts)), ops, dl


def page_source(r, face):
    """the page's LaTeX and its displays [(latex, ops, delims, numbered)]: paragraphs of 20-60 words, a display after
    each; 9 displays, more than a page holds, so the first page is full (G5)"""
    lang = "de" if r.random() < 0.3 else "en"
    body, disp = [], []
    for k in range(9):
        par = " ".join(ST.tokens(r, lang, r.randint(20, 60), start=True))
        body.append(par if par.endswith(".") else par.rstrip(",;:") + ".")
        latex, ops, dl = display(r)
        num = r.random() < 0.7
        env = "equation" if num else "equation*"
        body.append("\\begin{%s}\\special{fs:d%d}%s\\end{%s}" % (env, k, latex, env))
        disp.append({"latex": latex, "ops": ops, "delims": dl, "numbered": num})
    tex = (BASE + FACES[face] + "\\pagestyle{empty}\n\\begin{document}\\showboxdepth=10000 \\showboxbreadth=1000000 "
           "\\tracingoutput=1 \\tracingonline=0 \\typeout{FSPAPER=\\the\\paperwidth,\\the\\paperheight}\n"
           + "\n\n".join(body) + "\n\\end{document}\n")
    return tex, disp, lang


def pdflatex(d, name, tex):
    with open(os.path.join(d, name + ".tex"), "w", encoding="utf-8") as fh: fh.write(tex)
    env = dict(os.environ, TEXMFVAR=os.environ.get("TEXMFVAR", ""))
    p = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", name + ".tex"], cwd=d, env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if p.returncode: raise ValueError("pdflatex %s/%s.tex: exit %d" % (d, name, p.returncode))
    return W._read(os.path.join(d, name + ".log")).decode("latin-1")


# ---------------------------------------------------------------- the shipped box -> fonts, lines, glyphs

def _p_box_finite(body):
    """pdfwrite's box reader takes a glue set only with an order (its (fil{0,3}) needs "fi"), so a finite one, every
    justified line's, was read as none and the line set at its natural width (gs_disagree 0.70 on the first page).
    This reads the finite one too; pdfwrite itself is not changed here (it is the clean-room writer)"""
    n = W._p_box(body)
    gm = re.search(r", glue set (- )?(\d+\.\d+)(?=,|$)", W.BOX_RE.match(body).group(5))
    if gm and not n.glue_sign: n.glue_sign, n.glue_set, n.glue_order = (-1 if gm.group(1) else 1), float(gm.group(2)), 0
    return n


def read_log(path):
    """pdfwrite.read_log with _p_box_finite as its box reader for this one read; pdfwrite's table is restored, so
    no other caller in the process sees the change"""
    saved = W.ITEMS
    W.ITEMS = ((saved[0][0], _p_box_finite),) + tuple(saved[1:])
    try:
        return W.read_log(path)
    finally:
        W.ITEMS = saved


def font_idents(d, face, idents, cache):
    """identifier -> (tfm, size sp): TeX names each font by its NFSS identifier (OML/ntxmi/m/it/7.3), so a probe with
    the same preamble selects each and prints \\fontname; the selected font must carry the same identifier"""
    todo = sorted(i for i in idents if (face, i) not in cache)
    if todo:
        sel = []
        for i in todo:
            e, f, s, h, z = i.split("/")
            sel.append("\\fontencoding{%s}\\fontfamily{%s}\\fontseries{%s}\\fontshape{%s}\\fontsize{%s}{0}\\selectfont"
                       "\\typeout{FSFONT \\expandafter\\string\\the\\font=\\fontname\\font}" % (e, f, s, h, z))
        log = pdflatex(d, "fonts", BASE + FACES[face] + "\\begin{document}" + "\n".join(sel) + "\\end{document}\n")
        for m in re.finditer(r"FSFONT \\(\S+)=(\S+?)(?: at (\d+(?:\.\d+)?)pt)?$", log, re.M):
            name, size = m.group(2), W.sp(m.group(3)) if m.group(3) else W.TFM(m.group(2)).designsize
            cache[face, m.group(1)] = (name, size)
    missing = [i for i in idents if (face, i) not in cache]
    if missing: raise ValueError("%s: no font for %s" % (face, missing))
    return {i: [W.FontRef.get(*cache[face, i])] for i in idents}


def _chars(n, out):
    if n.kind == "char": out.add(n.font)
    for c in n.children: _chars(c, out)
    return out


def _marker(n):
    if n.kind == "special" and n.text.startswith("fs:d"): return int(n.text[4:])
    for c in n.children:
        k = _marker(c)
        if k is not None: return k
    return None


def _has_char(n):
    return n.kind == "char" or any(_has_char(c) for c in n.children)


def lines_of(box, h, top, out):
    """the page's lines: every hbox holding a character, reached from the shipped box through vboxes only, with its
    reference point (h, baseline); pdfwrite's own vertical walk (glue set as TeX sets it)"""
    acc, v = W._glue_set_out(box), top
    for n in box.children:
        if n.kind == "hbox":
            v += n.h
            if _has_char(n): out.append((n, h + n.shift, v))
            v += n.d
        elif n.kind == "vbox":
            lines_of(n, h + n.shift, v, out); v += n.h + n.d
        elif n.kind == "rule": v += n.h + n.d
        elif n.kind == "glue": v += W._gw(n, box, acc)
        elif n.kind == "kern": v += n.w
    return out


def outline(ol, f, code):
    """(polygons about the origin in px, glyph name): a real font's own name; a virtual font draws its packet's base
    glyphs (vf.py), named by the base glyph when the packet sets one, else by the names joined with +"""
    v = VF.load(f.name, f.size)
    if not v:
        polys, name, _ = ol._real(f.name, f.size, code)
        return polys, name
    chars, rules = v.packet(code)
    if rules: raise ValueError("%s code %d draws a rule" % (f.name, code))
    polys, names = [], []
    for bn, bs, c, h, dv in chars:
        p, nm, _ = ol._real(bn, bs, c)
        names.append(nm); polys.extend([[(x + h * ol.k, y + dv * ol.k) for x, y in q] for q in p])
    return polys, "+".join(names)


def page_glyphs(root, ol):
    """per line: (line box, h, baseline, display index or None, [('char', FontRef, code, h, v) | ('rule', ...)])"""
    out = []
    for box, h, v in lines_of(root, 0, 0, []):
        ops = []
        W._hlist(box, h, v, ops)
        out.append((box, h, v, _marker(box), [o for o in ops if o[0] != "color"]))
    return out


# ---------------------------------------------------------------- roles, truth, render

#: the large-symbols font of each face (its \\textfont3), and glyph-name stems: an n-ary operator of c7's list,
#: the integral, a delimiter; an extensible delimiter's piece ends so
EXT = {"newtx": "ntxexx", "libertinus": "libertinust1-mathex", "euler": "zeuex", "fourier": "fourier-mex"}
OPNAME = re.compile(r"^(summation|product|union|intersection|coproduct|circleplus|circlemultiply|logicalor|logicaland|"
                    r"uni2211|uni220F|uni22C3|uni22C2|uni2210|uni2A01|uni2A02|uni22C1|uni22C0)")
INTNAME = re.compile(r"^(integral|uni222B)")
DELIMNAME = re.compile(r"^(paren|bracket|brace)(left|right)?")
PIECE = re.compile(r"(tp|bt|ex|mid)[A-Z]?$|\.(top|bot|ext|mid|ex)$")    # newtx: parenlefttpA
SRCOP = re.compile(r"\\(sum|prod|bigcup|bigcap|coprod|bigoplus|bigotimes|bigvee|bigwedge)(?![A-Za-z])")
SRCDELIM = re.compile(r"\\[{}]|[()\[\]]")


def _unicode_piece(name):
    """libertinust1math names an extensible's pieces by Unicode: U+239B-23AD, the paren, bracket and brace pieces"""
    m = re.match(r"^uni(23[9A][0-9A-F])(\.|$)", name)
    return bool(m) and 0x239B <= int(m.group(1), 16) <= 0x23AD


def role(face, font, name):
    """bigop, int, delim-sized, delim-piece, delim-plain or None, by the glyph's own font and name"""
    ext = font.startswith(EXT[face])
    if ext and _unicode_piece(name): return "delim-piece"
    if ext and OPNAME.match(name): return "bigop"
    if ext and INTNAME.match(name): return "int"
    if not DELIMNAME.match(name): return None
    if not ext: return "delim-plain"
    return "delim-piece" if PIECE.search(name) else "delim-sized"


def _number_glyphs(gl):
    """a numbered display's tag: the text glyphs from its last parenleft to the line's end"""
    for i in range(len(gl) - 1, -1, -1):
        if gl[i]["name"] == "parenleft" and gl[i]["role"] == "delim-plain": return list(range(i, len(gl)))
    raise ValueError("a numbered display with no tag")


def count_guard(disp, gl):
    """G4: the display's source operators and delimiters each found once (a piece stack counts one delimiter)"""
    ops = sum(1 for g in gl if g["role"] == "bigop")
    stacks = {g["origin_px"][0] for g in gl if g["role"] == "delim-piece"}
    dl = sum(1 for g in gl if g["role"] in ("delim-plain", "delim-sized")) + len(stacks)
    want_ops, want_dl = len(SRCOP.findall(disp["latex"])), len(SRCDELIM.findall(disp["latex"]))
    if (ops, dl) != (want_ops, want_dl):
        raise ValueError("display %r: %d operators, %d delimiters found; the source has %d, %d"
                         % (disp["latex"], ops, dl, want_ops, want_dl))


def _rect(x0, y0, x1, y1):
    return [[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]]


def truth_of(face, root, ol, disp):
    """glyphs, rules, lines, formulas (synth's fields where they mean the same) and the polygons, in px"""
    k, glyphs, rules, lines, polys, rpolys = ol.k, [], [], [], [], []
    for li, (box, h, v, mk, ops) in enumerate(page_glyphs(root, ol)):
        first, rfirst = len(glyphs), len(rules)
        for o in ops:
            if o[0] == "rule":
                _, x, vb, w, ht = o
                b = [(x + ORIGIN) * k, (vb - ht + ORIGIN) * k, (x + w + ORIGIN) * k, (vb + ORIGIN) * k]
                rules.append({"box_px": b, "line": li, "formula": mk}); rpolys.append(_rect(*b)); continue
            _, f, code, x, y = o
            shape, name = outline(ol, f, code)
            x0, y0 = (x + ORIGIN) * k, (y + ORIGIN) * k
            pp = [[(px + x0, py + y0) for px, py in p] for p in shape]
            pts = [q for p in pp for q in p]
            t = f.tfm
            glyphs.append({"ink_px": S._box(pts) if pts else None, "origin_px": [x0, y0],
                           "adv_px": [x0, y0 - t.height(code) * k, x0 + t.width(code) * k, y0 + t.depth(code) * k],
                           "label": S._label(name, f.name), "name": name, "font": f.name, "code": code,
                           "size_pt": f.size / PT, "line": li, "formula": mk, "role": role(face, f.name, name)})
            polys.append(pp)
        gl = glyphs[first:]
        if mk is not None and disp[mk]["numbered"]:
            for i in _number_glyphs(gl): gl[i]["role"] = "number"; gl[i]["formula"] = None
        lines.append({"box_px": S._union([g["ink_px"] for g in gl] + [r["box_px"] for r in rules[rfirst:]]),
                      "baseline_px": (v + ORIGIN) * k, "glyphs": list(range(first, len(glyphs))),
                      "rules": list(range(rfirst, len(rules))), "formula": mk, "column": 0})
    formulas = []
    for mk, dsp in enumerate(disp):
        ls = [i for i, ln in enumerate(lines) if ln["formula"] == mk]
        if not ls: continue                                   # on a later page (G5)
        gl = [g for g in glyphs if g["formula"] == mk]
        num = [i for i in lines[ls[0]]["glyphs"] if glyphs[i]["role"] == "number"]
        count_guard(dsp, gl)
        formulas.append({"kind": "display", "marker": mk, "latex": dsp["latex"], "lines": ls,
                         "glyphs": [i for i, g in enumerate(glyphs) if g["formula"] == mk],
                         "box_px": S._union([g["ink_px"] for g in gl] + [r["box_px"] for r in rules if r["formula"] == mk]),
                         "number": {"glyphs": num, "text": "".join(glyphs[i]["label"] for i in num)} if num else None})
    return glyphs, rules, lines, formulas, polys, rpolys


def gs_page(pdf, dpi):
    """Ghostscript's own render of the born PDF's first page at dpi, antialiased (ink <= 127: about half coverage,
    as on the outline page): (width, height, bytes)"""
    pgm = pdf[:-4] + "-gs.pgm"
    p = subprocess.run(["gs", "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-sDEVICE=pgmraw", "-r%d" % dpi,
                        "-dTextAlphaBits=4", "-dGraphicsAlphaBits=4", "-dFirstPage=1", "-dLastPage=1",
                        "-sOutputFile=" + pgm, pdf], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=True)
    raw = W._read(pgm)
    os.remove(pgm)
    m = re.match(rb"P5\s+(?:#[^\n]*\n)*(\d+)\s+(\d+)\s+255\s", raw)
    if not m: raise ValueError("gs wrote no PGM for %s: %r" % (pdf, p.stdout[:200]))
    return int(m.group(1)), int(m.group(2)), raw[m.end():]


def ink_box(data, ww, win):
    """the ink (<= 127) bounding box inside win = [x0, y0, x1, y1) of a grey page, or None"""
    x0, y0, x1, y1 = win
    ys = [j for j in range(y0, y1) if min(data[j * ww + x0:j * ww + x1], default=255) <= 127]
    if not ys: return None
    xs = [i for i in range(x0, x1) if any(data[j * ww + i] <= 127 for j in range(ys[0], ys[-1] + 1))]
    return [xs[0], ys[0], xs[-1] + 1, ys[-1] + 1]


def gs_boxes(glyphs, lines, gs):
    """G2's oracle: each glyph's ink box in Ghostscript's render of the born PDF at GS_ZOOM x DPI, inside its outline
    box widened by GS_MARGIN device px, against its outline box (ink_px): the largest edge difference in page px.
    At 175 dpi gs hints (newtx's display union: 158 ink px to the outline's 109), so the place is compared where
    hinting moves an edge by a fraction of a page px. -> (largest line median, largest measured-role glyph)"""
    gw, gh, data = gs
    worst_line = worst_role = 0.0
    for ln in lines:
        ds = []
        for g in (glyphs[i] for i in ln["glyphs"]):
            if not g["ink_px"]: continue
            e = [v * GS_ZOOM for v in g["ink_px"]]
            win = [max(0, int(e[0]) - GS_MARGIN), max(0, int(e[1]) - GS_MARGIN), min(gw, int(e[2]) + GS_MARGIN + 1),
                   min(gh, int(e[3]) + GS_MARGIN + 1)]
            got = ink_box(data, gw, win)
            d = 99.0 if got is None else max(abs(got[k] - e[k]) for k in range(4)) / GS_ZOOM
            ds.append(d)
            if g["role"]: worst_role = max(worst_role, d)
        if ds: worst_line = max(worst_line, statistics.median(ds))
    return round(worst_line, 3), round(worst_role, 3)


def build(face, seed, d, cache):
    """one page: born.pdf by pdflatex, truth from its shipped box, clean/scan/owner rendered from the outlines"""
    r = random.Random(seed); r.faces = False
    tex, disp, lang = page_source(r, face)
    log = pdflatex(d, "born", tex)
    pw, ph = (W.sp(x) for x in re.search(r"FSPAPER=([\d.]+)pt,([\d.]+)pt", log).groups())
    loaded, roots = read_log(os.path.join(d, "born.log"))
    root = roots[0]
    W.resolve_fonts(root, font_idents(d, face, _chars(root, set()), cache))
    ol = S.Outlines(DPI)
    glyphs, rules, lines, formulas, gp, rp = truth_of(face, root, ol, disp)
    w, h = int(pw * ol.k + 0.999), int(ph * ol.k + 0.999)
    cov = A.coverage([p for e in gp + rp for p in e], w, h)
    clean = A.scan(cov, w, h, 1, S.CLEAN)
    own, inkn, shared = S.owners(gp + rp, clean, w, h)
    for i, e in enumerate(glyphs + rules): e["ink_px_count"], e["shared_px_count"] = inkn[i], shared[i]
    ink = sum(1 for c in clean if c <= 127)
    line_d, role_d = gs_boxes(glyphs, lines, gs_page(os.path.join(d, "born.pdf"), DPI * GS_ZOOM))
    chk = {"ink_px": ink, "ink_unowned": ink - sum(inkn), "gs_line_px": line_d, "gs_role_px": role_d,
           "pages_set": len(roots), "displays_kept": len(formulas)}
    if chk["ink_unowned"] or line_d > GS_LINE_LIMIT or role_d > GS_ROLE_LIMIT:
        raise ValueError("%s seed %d breaks a check: %r" % (face, seed, chk))
    noise = S.MODELS[MODEL][1]
    truth = {"page": {"format": "faceset1", "dpi": DPI, "width_px": w, "height_px": h, "lang": lang, "face": face,
                      "preamble": BASE + FACES[face], "seed": seed, "model": MODEL, "noise": dict(noise, seed=seed),
                      "frame": {"origin": "top-left", "y": "down", "box": "[x0,y0,x1,y1]", "unit": "px",
                                "pixel": "pixel (i,j) covers [i,i+1)x[j,j+1)"},
                      "owner": {"file": "owner.pgm", "values": "glyph k: k+1; rule r: G+1+r; 0 paper"},
                      "source": ST.SOURCE, "born": "born.pdf (pdflatex, page 1 only)", "checks": chk,
                      "roles": "bigop: c7's n-ary operators; int; delim-plain (a text-size glyph), delim-sized (one "
                               "extension glyph), delim-piece (an extensible's piece); number: a display's tag",
                      "limits": "inline maths is not marked: its glyphs are text glyphs of their line"},
             "glyphs": glyphs, "rules": rules, "lines": lines, "formulas": formulas}
    return truth, w, h, clean, A.scan(cov, w, h, seed, noise), own




def make_set(out, n, first):
    cache = {}
    for face in FACES:
        for i in range(n):
            d = os.path.join(out, face, "p%04d" % (i + 1))
            os.makedirs(d, exist_ok=True)
            S.write(d, build(face, first + i, d, cache))
            for x in ("born.log", "born.aux", "fonts.tex", "fonts.log", "fonts.aux", "fonts.pdf"):
                if os.path.exists(os.path.join(d, x)): os.remove(os.path.join(d, x))
            print(face, d, flush=True)


# ---------------------------------------------------------------- the histogram (c7's measure)

BINS = [0.2 * i for i in range(16)]


def ratios(truth):
    """per role: ink height / the page's median line height over lines that hold no display (c7: glyphs[].ink_px
    y1 - y0 over lines[].box_px heights); extensible pieces also summed per stack (delim-stack)"""
    hs = [ln["box_px"][3] - ln["box_px"][1] for ln in truth["lines"] if ln["formula"] is None and ln["box_px"]]
    med = statistics.median(hs)
    out, stacks = {}, {}
    for g in truth["glyphs"]:
        if g["formula"] is None or g["role"] is None or not g["ink_px"]: continue    # a tag: formula None
        out.setdefault(g["role"], []).append((g["ink_px"][3] - g["ink_px"][1]) / med)
        if g["role"] == "delim-piece":
            b = stacks.setdefault((g["line"], round(g["origin_px"][0], 3)), [1e9, -1e9])
            b[0], b[1] = min(b[0], g["ink_px"][1]), max(b[1], g["ink_px"][3])
    out["delim-stack"] = [(b[1] - b[0]) / med for b in stacks.values()]
    return out, med


def hist(out):
    rows = ["face\trole\tn\tmin\tp05\tmedian\tp95\tmax\t" + "\t".join("%.1f-" % b for b in BINS)]
    for face in sorted(os.listdir(out)):
        if not os.path.isdir(os.path.join(out, face)): continue
        acc, meds = {}, []
        for p in sorted(os.listdir(os.path.join(out, face))):
            with open(os.path.join(out, face, p, "truth.json"), encoding="utf-8") as fh: t = json.load(fh)
            rr, med = ratios(t); meds.append(med)
            for k, v in rr.items(): acc.setdefault(k, []).extend(v)
        for k in ("bigop", "int", "delim-plain", "delim-sized", "delim-piece", "delim-stack"):
            v = sorted(acc.get(k, []))
            if not v: rows.append("%s\t%s\t0" % (face, k)); continue
            q = lambda f: v[min(len(v) - 1, int(f * len(v)))]
            cnt = [sum(1 for x in v if b <= x < b + 0.2) for b in BINS[:-1]] + [sum(1 for x in v if x >= BINS[-1])]
            rows.append("%s\t%s\t%d\t%.3f\t%.3f\t%.3f\t%.3f\t%.3f\t%s" % (face, k, len(v), v[0], q(0.05), q(0.5),
                        q(0.95), v[-1], "\t".join(map(str, cnt))))
        rows.append("%s\tmedian-line-px\t%d\t%.2f\t\t%.2f\t\t%.2f" % (face, len(meds), min(meds),
                    statistics.median(meds), max(meds)))
    return "\n".join(rows)


def main(argv=None):
    a = sys.argv[1:] if argv is None else argv
    if a[:1] == ["--hist"]:
        print(hist(a[1])); return 0
    make_set(a[0], int(a[1]), int(a[2]) if len(a) > 2 else 900001)
    return 0


if __name__ == "__main__":
    sys.exit(main())
