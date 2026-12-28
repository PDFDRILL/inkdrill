"""unitscore.py -- layer B: a reader's symbol units scored against synth's owner map, per glyph class.

Why: the board scores a whole reading; a per-layer number says which layer lost the formula. synth's owner.pgm
knows which glyph owns each ink pixel, so a reader's units (pdfreader --units, gd3 lines --units: one box per
symbol, R-SCAN-10/13) can be scored with no judging: a glyph cut into several units, several glyphs in one unit, a
glyph in no unit, a unit on no glyph. Coordinator 2026-12-28: every row carries coverage, the maths glyphs the reader
never sent to the maths path counted as NOT REACHED (layer L's loss), never dropped from the denominator.

G1  per page: maths glyphs (truth glyphs in maths mode, and fraction bars) = reached + unreported + not_reached
    (+ no_ink); reached =
    held + broken + lost (+ no_ink, glyphs that own no pixel, apart); units = single + merged + noise
G2  a glyph is reached when its ink box centre lies in the region of a reading line that carries units; else
    UNREPORTED when it lies in a line whose text holds maths (\\( or \\[) yet carries no units: the reader read it
    and --units did not write it (pdfreader 85a1f29: units on display records only, linesjson.c; fb 2026-12-28), an
    output gap, not layer L; else NOT REACHED
G3  share(g, u) = g's owned pixels inside u's box / g's owned pixels; T (an argument, default 0.25) decides held
    (one unit >= T), broken (two or more), lost (none); a unit with two or more glyphs >= T is merged (its glyphs
    count as merged too), with none is noise
G4  the frame: box_pt is PDF points from the media box's top-left (R-SCAN-13), so px = pt * dpi / 72 on synth's
    page; a region is px at units_frame's dpi on the crop box (= media box on these pages)
G6  an accent and its base (the truth's ACCENT node) in one unit are one symbol, as a reader should give them
    (eqlists 2026-12-28): the accent counts as accent_joined and folds into its base, so the unit is merged only
    when two or more independent glyphs remain; an accent held where its base is held, never in one unit with it,
    counts as accent_split
G7  gd3's symbol level (d0 2026-12-28): `gd3 lines --hypotheses PDF` writes, on every math record, "symbols"
    [{c, p, bbox}], bbox in page px at gd3's 400 dpi (the GD3Sym blob2tex reads); scored as units. `gd3 units`
    writes band groups (a stacked script pair, a bar with its denominator, one group by design): its rows are
    groups, not symbols, and the reader name must say so
G8  --layer G: for each glyph a unit holds alone, the unit's top label against the glyph's key (the token, ALIAS
    normalised; a function name's glyph by its printed letter): right, case (equal ignoring case), wrong
G5  two reading forms: pdfreader's <page>.lines.json (maths lines carry units) and gd3's `gd3 units PDF PAGE` text,
    <page>.units (every band line: L l module x0 y0 x1 y1, U i line word tree x0 y0 x1 y1, px at GD3_DPI 400 on the
    crop box: GLYPHDRILL3 src/gd3.c cmd_units, src/page/page.h)
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import re
import sys

from . import latexmath as L
from .texmath import BIN, CLOSE, OP, OPEN, ORD, PUNCT, REL

T_DEFAULT = 0.25
GD3_DPI = 400.0                                    # GLYPHDRILL3 src/page/page.h: gs -r400 -dUseCropBox
#: the glyph classes, in report order; a class column of "all" is the row's total
CLASSES = ("letter", "digit", "greek", "binrel", "delim", "bigop", "punct", "accent", "func", "rule", "other")
MC_CLASS = {OP: "bigop", BIN: "binrel", REL: "binrel", OPEN: "delim", CLOSE: "delim", PUNCT: "punct"}
FIELDS = ("maths", "reached", "unreported", "not_reached", "held", "broken", "merged", "lost", "no_ink", "accent_joined",
          "accent_split")
UNIT_FIELDS = ("units", "single", "merged_units", "noise")
G_FIELDS = ("held", "alone", "right", "case", "wrong")
#: one spelling per symbol for layer G (readers write \leq, the truth \le); \mathrm{x} and the like are unwrapped
ALIAS = {"\\leq": "\\le", "\\geq": "\\ge", "\\ast": "*", "\\neq": "\\ne", "\\to": "\\rightarrow",
         "\\gets": "\\leftarrow", "\\lbrace": "\\{", "\\rbrace": "\\}", "\\vert": "|", "\\lvert": "|",
         "\\rvert": "|", "\\colon": ":", "\\varnothing": "\\emptyset", "\\land": "\\wedge", "\\lor": "\\vee",
         "\\lnot": "\\neg", "\\owns": "\\ni", "'": "\\prime", "\\textasteriskcentered": "*", "−": "-",
         # one printed shape, whatever structure it serves (that is layer S's): a macron, an overline, a fraction
         # bar and a minus are one horizontal bar (set5: \\bar read "-" 191 times was spelling, not misreading)
         "\\bar": "-", "\\overline": "-", "\\frac-bar": "-"}
#: a delimiter's size command is not its identity: \\bigl( is ( (set1: 12 such pairs)
SIZED = re.compile(r"^\\(?:Bigg|bigg|Big|big)[lrm]?(?=\S)")   # longest first
WRAPPERS = ("\\mathrm{", "\\mathbf{", "\\mathit{", "\\mathsf{", "\\boldsymbol{", "\\text{", "\\operatorname{")


def glyph_class(tex):
    """a truth glyph's class from its token, by TeX's math codes (a function name's letters are "func")"""
    if tex in L.ACCENTS: return "accent"
    if len(tex) == 1 and tex.isascii() and tex.isalpha(): return "letter"
    if len(tex) == 1 and tex.isdigit(): return "digit"
    if tex.startswith("\\") and (tex[1:] in L.GREEK or tex[1:] in L.UGREEK): return "greek"
    if tex.startswith("\\") and tex[1:] in L.BIGOP: return "bigop"
    if tex.startswith("\\") and tex[1:] in L.LOGLIKE + L.LIMLIKE: return "func"
    mc = L.mathchar(tex)
    if mc is None: return "other"
    return MC_CLASS.get(mc[0], "other") if mc[0] != ORD else "other"


def norm_label(x):
    """G8: one spelling: a wrapper's argument (\\mathrm{d} -> d), then ALIAS"""
    x = SIZED.sub("", (x or "").strip())
    for w in WRAPPERS:
        if x.startswith(w) and x.endswith("}"): x = x[len(w):-1].strip(); break
    return ALIAS.get(x, x)


def glyph_key(g):
    """G8: what a reader should call this glyph: a function name's glyph its printed letter, else its token"""
    return norm_label(g["label"] if glyph_class(g["tex"]) == "func" else g["tex"])


def read_owner(path):
    """owner.pgm (16 bit, big-endian): (w, h, bytes); the owner of pixel i is data[2i] << 8 | data[2i + 1]"""
    with open(path, "rb") as fh: b = fh.read()
    magic, dims, maxval, data = b.split(b"\n", 3)
    if magic != b"P5" or maxval != b"65535": raise ValueError("%s: not a 16-bit PGM" % path)
    w, h = map(int, dims.split())
    return w, h, data


def elements(truth):
    """the maths elements: [(owner value, class, ink box)] for maths glyphs and every rule (fraction bars)"""
    G = truth["glyphs"]
    out = [(k + 1, glyph_class(g["tex"]), g["ink_px"]) for k, g in enumerate(G) if g["mode"] == "math"]
    out += [(len(G) + 1 + r, "rule", ru["box_px"]) for r, ru in enumerate(truth["rules"])]
    return out


def accent_bases(truth):
    """G6: accent owner value -> the owner values of its base's glyphs, from every formula's ACCENT nodes"""
    out = {}
    def glyphs_of(n):
        return list(n.get("glyphs", [])) + [g for k in n.get("kids", []) for g in glyphs_of(k["node"])]
    def walk(n):
        if n["kind"] == "ACCENT":
            kids = {k["role"]: k["node"] for k in n["kids"]}
            base = {g + 1 for g in glyphs_of(kids["base"])}
            for a in glyphs_of(kids["accent"]): out[a + 1] = base
        for k in n.get("kids", []): walk(k["node"])
    for f in truth.get("formulas", []):
        if f.get("mexpr"): walk(f["mexpr"])
    return out


def bare_maths_lines(reading, dpi):
    """G2: region boxes (page px) of reading lines whose text holds maths but that carry no units"""
    out = []
    for page in reading.get("pages", []):
        rdpi = (page.get("units_frame") or {}).get("px", {}).get("dpi", 400)
        for ln in page.get("lines", []):
            t = ln.get("text") or ""
            if ln.get("units") or ln.get("symbols") or not ("\\(" in t or "\\[" in t) or not ln.get("region"):
                continue
            rg = ln["region"]; s = dpi / float(rdpi)
            out.append((rg["top_left_x"] * s, rg["top_left_y"] * s, (rg["top_left_x"] + rg["width"]) * s,
                        (rg["top_left_y"] + rg["height"]) * s))
    return out


def unit_lines(reading, dpi):
    """G2, G4: [(region box in page px, [unit boxes in page px])] for each reading line that carries units"""
    out = []
    for page in reading.get("pages", []):
        fr = page.get("units_frame") or {}
        rdpi = fr.get("px", {}).get("dpi", 400)
        for ln in page.get("lines", []):
            if not (ln.get("units") or ln.get("symbols")): continue
            rg = ln["region"]; s = dpi / float(rdpi)
            region = (rg["top_left_x"] * s, rg["top_left_y"] * s, (rg["top_left_x"] + rg["width"]) * s,
                      (rg["top_left_y"] + rg["height"]) * s)
            if ln.get("units"):
                boxes = [tuple(v * dpi / 72.0 for v in u["box_pt"]) for u in ln["units"]]
                labels = [(u.get("cand") or [[""]])[0][0] for u in ln["units"]]
            else:                                                                        # G7
                boxes = [tuple(v * s for v in u["bbox"]) for u in ln["symbols"]]
                labels = [u.get("c", "") for u in ln["symbols"]]
            out.append((region, boxes, labels))
    return out


def gd3_unit_lines(text, dpi):
    """G5: gd3 units' records as unit_lines: [(L region, [its U boxes])] for band lines that hold a unit"""
    s, regions, boxes = dpi / GD3_DPI, {}, collections.defaultdict(list)
    for ln in text.splitlines():
        f = ln.split()
        if f[:1] == ["L"] and len(f) == 7: regions[int(f[1])] = tuple(float(v) * s for v in f[3:7])
        elif f[:1] == ["U"] and len(f) == 9: boxes[int(f[2])].append(tuple(float(v) * s for v in f[5:9]))
    missing = set(boxes) - set(regions)
    if missing: raise ValueError("gd3 units: units on lines with no L record: %s" % sorted(missing)[:5])
    return [(regions[l], boxes[l], [None] * len(boxes[l])) for l in sorted(boxes)]   # groups: no label


def shares(box, w, h, own):
    """owner value -> owned pixels inside a page-px box (pixel (i, j) counts when its centre is inside)"""
    x0, y0, x1, y1 = box
    c = collections.Counter()
    for j in range(max(0, int(y0 + 0.5 - 1e-9)), min(h, int(y1 + 0.5))):
        row = own[2 * j * w:2 * (j + 1) * w]
        for i in range(max(0, int(x0 + 0.5 - 1e-9)), min(w, int(x1 + 0.5))):
            v = row[2 * i] << 8 | row[2 * i + 1]
            if v: c[v] += 1
    return c


def score_page(truth, owner, reading, t=T_DEFAULT, conf=None):
    """G1-G3, G8: {class: Counter(FIELDS + G_FIELDS)} with "all", and Counter(UNIT_FIELDS). reading: a lines.json
    object, gd3 units' text (str), or None; conf: a Counter to receive layer G's (key, label) pairs"""
    w, h, own = owner
    els = elements(truth)
    n_own = shares((0, 0, w, h), w, h, own)
    dpi = truth["page"]["dpi"]
    lines = (gd3_unit_lines(reading, dpi) if isinstance(reading, str) else unit_lines(reading, dpi)) if reading else []
    bare = bare_maths_lines(reading, dpi) if reading and not isinstance(reading, str) else []
    bases = accent_bases(truth)
    unit_hits, units = collections.defaultdict(int), collections.Counter()
    merged_els, joined, alone = set(), set(), {}
    for _, boxes, labels in lines:
        for b, lab in zip(boxes, labels):
            sh = shares(b, w, h, own)
            held = {v for v, n in sh.items() if n_own[v] and n >= t * n_own[v]}
            folded = {v for v in held if bases.get(v, set()) & held}       # G6: an accent with its base
            joined |= folded
            free = held - folded
            units["units"] += 1
            units["noise" if not held else "single" if len(free) <= 1 else "merged_units"] += 1
            for v in held: unit_hits[v] += 1
            if len(free) > 1: merged_els.update(free)
            if len(free) == 1 and lab is not None: alone.setdefault(next(iter(free)), []).append(lab)
    out = collections.defaultdict(collections.Counter)
    G = truth["glyphs"]
    for v, cls, box in els:
        for key in (cls, "all"): out[key]["maths"] += 1
        if box is None or not n_own[v]: f = ("no_ink",)
        elif not any(_inside(_centre(box), ln[0]) for ln in lines):
            f = ("unreported",) if any(_inside(_centre(box), rg) for rg in bare) else ("not_reached",)
        else:
            k = unit_hits[v]
            f = ("reached", "lost" if k == 0 else "held" if k == 1 else "broken") + (("merged",) if v in merged_els else ())
            if v in joined: f += ("accent_joined",)
            elif v in bases and k and any(unit_hits[b] for b in bases[v]): f += ("accent_split",)
            if k == 1 and len(alone.get(v, ())) == 1: f += _layer_g(G[v - 1] if v <= len(G) else None, alone[v][0], conf)
        for key in (cls, "all"):
            for x in f: out[key][x] += 1
    return out, units


def _layer_g(g, label, conf):
    """G8: ("alone", "right" | "case" | "wrong") for a glyph one unit holds alone; a rule's key is "-" (a bar)"""
    key = glyph_key(g) if g is not None else "-"
    got = norm_label(label)
    if conf is not None: conf[(key, got)] += 1
    return ("alone", "right" if got == key else "case" if got.lower() == key.lower() else "wrong")


def _centre(b): return ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)
def _inside(p, b): return b[0] <= p[0] <= b[2] and b[1] <= p[1] <= b[3]


def find_reading(rdir, page):
    """the page's reading: <rdir>/<page>/**/<page>.lines.json or <page>.units (the shallowest), or None; both
    forms in one page folder are refused (which one is scored must not depend on the walk)"""
    hits = [sorted(glob.glob(os.path.join(rdir, page, "**", page + ext), recursive=True), key=len)
            for ext in (".lines.json", ".units")]
    if hits[0] and hits[1]: raise ValueError("%s: both a lines.json and a gd3 units reading" % page)
    return (hits[0] or hits[1] or [None])[0]


def rows(setdir, rdir, reader, t=T_DEFAULT, pages=None, layer="B", conf=None):
    """TSV rows: page, reader, class, then layer B's FIELDS and UNIT_FIELDS (units only on class "all") or layer
    G's G_FIELDS; a set total as page ALL. conf: a Counter for layer G's (key, label) pairs over the set"""
    pages = pages or sorted(p for p in os.listdir(setdir) if os.path.exists(os.path.join(setdir, p, "truth.json")))
    tot, utot, out = collections.defaultdict(collections.Counter), collections.Counter(), []
    for p in pages:
        with open(os.path.join(setdir, p, "truth.json"), encoding="utf-8") as fh: truth = json.load(fh)
        rp = find_reading(rdir, p)
        reading = None
        if rp:
            with open(rp, encoding="utf-8") as fh: reading = fh.read() if rp.endswith(".units") else json.load(fh)
        sc, un = score_page(truth, read_owner(os.path.join(setdir, p, "owner.pgm")), reading, t, conf)
        out += _emit(p + ("" if rp else " (no reading)"), reader, sc, un, layer)
        for k, c in sc.items(): tot[k].update(c)
        utot.update(un)
    return out + _emit("ALL", reader, tot, utot, layer)


def header(layer="B"):
    return ("page", "reader", "class") + (FIELDS + UNIT_FIELDS if layer == "B" else G_FIELDS)


def _emit(page, reader, sc, un, layer="B"):
    if layer == "G": return [[page, reader, k] + [sc[k][f] for f in G_FIELDS] for k in ("all",) + CLASSES if sc[k]["maths"]]
    return [[page, reader, k] + [sc[k][f] for f in FIELDS] + ([un[f] for f in UNIT_FIELDS] if k == "all" else
            [""] * len(UNIT_FIELDS)) for k in ("all",) + CLASSES if sc[k]["maths"]]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m inkdrill.unitscore", description=__doc__.splitlines()[0])
    ap.add_argument("setdir", help="a synth set (pNNNN/truth.json, owner.pgm)")
    ap.add_argument("readings", help="a folder with <page>/**/<page>.lines.json (pdfreader --units) or "
                                     "<page>.units (gd3 units PDF PAGE)")
    ap.add_argument("--reader", required=True, help="the reader's name for the rows (e.g. pdfreader-976b45a)")
    ap.add_argument("--t", type=float, default=T_DEFAULT, help="the share a unit must hold of a glyph (G3)")
    ap.add_argument("--layer", choices=("B", "G"), default="B", help="B: segmentation (default); G: labels (G8)")
    ap.add_argument("--confusions", help="layer G: write the set's (key, label, count) table here, wrong and case")
    a = ap.parse_args(argv)
    conf = collections.Counter()
    print("\t".join(header(a.layer)))
    for r in rows(a.setdir, a.readings, a.reader, a.t, layer=a.layer, conf=conf): print("\t".join(str(x) for x in r))
    if a.confusions:
        with open(a.confusions, "w", encoding="utf-8") as fh:
            fh.write("key\tlabel\tcount\n")
            for (k, g), n in sorted(conf.items(), key=lambda x: (-x[1], x[0])):
                if k != g: fh.write("%s\t%s\t%d\n" % (k, g, n))
    return 0


if __name__ == "__main__":
    sys.exit(main())
