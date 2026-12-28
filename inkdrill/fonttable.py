"""fonttable.py -- one reference page per font: every printable ASCII code and the fi, fl, ff ligatures, repeated,
drawn and degraded exactly as synth draws and degrades its pages (glyphdrill3-d0's request, 2026-12-28: references
for its font layer that carry the scan's degradation, which outline references do not).

G1  a page holds each glyph of the font's codes 33-126 and its fi, fl, ff ligatures (found in its own lig/kern
    program), REPEATS times, each in its own grid cell; a code or ligature the font lacks is listed, never replaced
G2  the files are synth's (clean.pgm, scan.pgm, owner.pgm, truth.json, glyph records with synth's fields), so a
    reader of synth pages reads these; page.mix is "fonttable"
G3  every ink pixel is owned, no glyph shares an ink pixel with another, every ink box lies inside its cell
    (checked on every page; a page that breaks one is refused)
G4  the font, size, dpi, noise model and seed decide the bytes
"""
from __future__ import annotations

import argparse
import os
import sys

from . import aarender as A
from . import latexmath as L
from . import synth as S

SOURCE = {"file": "inkdrill/fonttable.py", "licence": "MIT (inkdrill, generated)"}
#: the fonts glyphdrill3-d0 asked for: (name in the request, TFM, size in pt). C059 is URW's Century Schoolbook
#: renamed (pncr8t over uncr8a.pfb); Times is NimbusRomNo9L (ptmr8t); LiberationSerif has no Type 1 here (dropped)
FONTS = (("CMR10", "cmr10", 10), ("CMMI10", "cmmi10", 10), ("CMR7", "cmr7", 7), ("CMMI7", "cmmi7", 7),
         ("C059-Roman", "pncr8t", 10), ("Utopia-Regular", "putr8t", 10), ("DejaVuSerif", "DejaVuSerif-tlf-t1", 10),
         ("NimbusRomNo9L-Regu", "ptmr8t", 10),
         # d0 2026-12-28, ibm50 has typewriter and sans pages: Courier (NimbusMono, pcrr8t: no fi fl ff, it is
         # monospaced), DejaVuSans, Helvetica (NimbusSanL, phvr8t)
         ("NimbusMonL-Regu", "pcrr8t", 10), ("DejaVuSans", "DejaVuSans-tlf-t1", 10), ("NimbusSanL-Regu", "phvr8t", 10))
REPEATS = 12                                      # 97 glyphs x 12 fit one A4 page at 10 pt (32 x 40 cells)
MARGIN = 40         # pt on every side: a reference page, not a LaTeX text block
PHASE = 0.6180339887498949                        # the golden ratio's fraction: repeat r is moved r * PHASE mod 1 px
LIGATURES = (("fi", "i"), ("fl", "l"), ("ff", "f"))
#: each table font's face (synth.FACE knows the fonts synth sets; these three it does not)
FACE = {"pncr8t": "upright", "putr8t": "upright", "DejaVuSerif-tlf-t1": "upright", "pcrr8t": "upright",
        "DejaVuSans-tlf-t1": "upright", "phvr8t": "upright"}


def glyph_codes(f):
    """G1: [(code, what)] for codes 33-126 the font has, then its ligatures; and the list of what it lacks"""
    have = [(c, chr(c)) for c in range(33, 127) if c in f.info]
    lack = [chr(c) for c in range(33, 127) if c not in f.info]
    lig = {chr(nxt): a[2] for nxt, a in f.lig_kern(ord("f")) if a[0] == "lig"} if ord("f") in f.info else {}
    for name, second in LIGATURES:
        if second in lig: have.append((lig[second], name))
        else: lack.append(name)
    return have, lack


def build(tfm, size_pt, dpi=175, model="ibm1", seed=1, ol=None):
    """G4: (truth, w, h, clean, scan, owner) for one font at one size"""
    ol = ol or S.Outlines(dpi)
    paper, noise, _ = S.MODELS[model]
    geo = S.Geo(paper, 1)
    f = L._tfm(tfm, int(size_pt * S.PT))
    k = ol.k
    cw, ch = 1.6 * size_pt * S.PT, 1.9 * size_pt * S.PT    # cell (sp): 1.6 quads wide, 1.9 sizes tall
    left, top, width, height = (MARGIN * S.PT, MARGIN * S.PT, geo.pw - 2 * MARGIN * S.PT, geo.ph - 2 * MARGIN * S.PT)
    cols = int(width // cw)
    have, lack = glyph_codes(f)
    if -(-len(have) * REPEATS // cols) * ch > height:
        raise ValueError("%s: %d glyphs x %d do not fit one page" % (tfm, len(have), REPEATS))
    w, h = int(geo.pw * k + 0.999), int(geo.ph * k + 0.999)
    glyphs, polys, lines = [], [], []
    for n, (code, what) in enumerate((c, wh) for c, wh in have for _ in range(REPEATS)):
        r = n % REPEATS
        row, col = divmod(n, cols)
        x0 = (left + col * cw + 0.15 * cw) * k + (r * PHASE) % 1.0
        y0 = (top + row * ch + 0.6 * ch) * k + (r * PHASE * 2) % 1.0
        shape, name, label = ol.glyph(f, code)
        pp = [[(x + x0, y + y0) for x, y in p] for p in shape]
        pts = [q for p in pp for q in p]
        ci = f.info[code]
        cell = [(left + col * cw) * k, (top + row * ch) * k, (left + (col + 1) * cw) * k, (top + (row + 1) * ch) * k]
        if row == len(lines): lines.append({"box_px": None, "baseline_px": None, "glyphs": [], "latex": None,
                                            "formulas": [], "column": 0})
        lines[row]["glyphs"].append(len(glyphs))
        glyphs.append({"ink_px": S._box(pts) if pts else None, "adv_px": [x0, y0 - ci[1] * k, x0 + ci[0] * k,
                       y0 + ci[2] * k], "origin_px": [x0, y0], "cell_px": cell, "label": label, "name": name,
                       "tex": what, "font": tfm, "size_pt": size_pt, "face": FACE.get(tfm) or S._face(tfm), "mode": "text",
                       "cmd": None, "line": row, "formula": None, "code": code, "repeat": r})
        polys.append(pp)
    for ln in lines:
        ln["box_px"] = S._union([glyphs[g]["ink_px"] for g in ln["glyphs"] if glyphs[g]["ink_px"]])
        ln["baseline_px"] = glyphs[ln["glyphs"][0]]["origin_px"][1]
    cov = A.coverage([p for e in polys for p in e], w, h)
    clean = A.scan(cov, w, h, 1, S.CLEAN)
    own, inkn, shared = S.owners(polys, clean, w, h)
    for g, a, b in zip(glyphs, inkn, shared): g["ink_px_count"], g["shared_px_count"] = a, b
    chk = checks(glyphs, clean)
    if chk["ink_unowned"] or chk["shared"] or chk["outside_cell"]:
        raise ValueError("fonttable %s breaks a check: %r" % (tfm, chk))
    truth = {"page": {"format": "synth1", "dpi": dpi, "width_px": w, "height_px": h, "lang": None,
                      "frame": {"origin": "top-left", "y": "down", "box": "[x0,y0,x1,y1]", "unit": "px",
                                "pixel": "pixel (i,j) covers [i,i+1)x[j,j+1)"},
                      "paper": paper, "columns": 1, "mix": "fonttable", "text": tfm, "faces": False,
                      "renderer": A.route(), "checks": chk, "source": SOURCE, "seed": seed,
                      "noise": dict(noise, seed=seed), "repeats": REPEATS, "lacks": lack,
                      "owner": {"file": "owner.pgm", "values": "glyph k: k+1; 0 paper", "rule": S.OWNER_RULE},
                      "limits": "one font per page; glyphs in cells, no words, no maths layout"},
             "glyphs": glyphs, "rules": [], "lines": lines, "formulas": []}
    return truth, w, h, clean, A.scan(cov, w, h, seed, noise), own


def checks(glyphs, clean):
    """G3, on every page: owned ink against the clean page's ink, shared ink, ink outside the glyph's cell"""
    ink = sum(1 for c in clean if c <= 127)
    owned = sum(g["ink_px_count"] for g in glyphs)
    shared = sum(1 for g in glyphs if g["shared_px_count"])
    out = sum(1 for g in glyphs if g["ink_px"] and not (g["cell_px"][0] <= g["ink_px"][0] and g["ink_px"][2] <=
              g["cell_px"][2] and g["cell_px"][1] <= g["ink_px"][1] and g["ink_px"][3] <= g["cell_px"][3]))
    return {"ink_px": ink, "owned_px": owned, "ink_unowned": ink - owned, "shared": shared, "outside_cell": out}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m inkdrill.fonttable", description=__doc__.splitlines()[0])
    ap.add_argument("outdir")
    ap.add_argument("--model", choices=sorted(S.MODELS), default="ibm1")
    ap.add_argument("--dpi", type=int, default=0, help="default: the noise model's own")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--only", nargs="*", help="only these fonts, by their name in FONTS (default: all)")
    a = ap.parse_args(argv)
    unknown = set(a.only or ()) - {req for req, _, _ in FONTS}
    if unknown: ap.error("not in FONTS: %s" % ", ".join(sorted(unknown)))
    dpi = a.dpi or S.MODELS[a.model][2]
    ol = S.Outlines(dpi)
    for i, (req, tfm, size) in enumerate(FONTS):
        if a.only and req not in a.only: continue
        page = build(tfm, size, dpi, a.model, a.seed * 100003 + i, ol)
        S.write(os.path.join(a.outdir, "%s-%dpt" % (req, size)), page)
        c = page[0]["page"]
        print("%s %s %dpt glyphs %d lacks %s ink %d unowned %d" % (req, tfm, size, len(page[0]["glyphs"]),
              ",".join(c["lacks"]) or "-", c["checks"]["ink_px"], c["checks"]["ink_unowned"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
