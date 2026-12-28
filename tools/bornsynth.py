#!/usr/bin/env python3
"""bornsynth.py -- a synth page's born PDF: its truth's glyphs and rules written as a text-layer PDF, so a reader's
stream route can be scored on the same truth as its scan route (coordinator 2026-12-28, layer L of pdfreader's
stream route).

    python3 tools/bornsynth.py SETDIR OUTDIR          # OUTDIR/pNNNN/pNNNN.pdf for every SETDIR/pNNNN/truth.json

G1  each glyph is set at its truth origin, in its truth font and size, by the code whose glyph name is its truth
    name; a virtual font's glyph is set as its packet's base glyphs at their offsets (as synth draws it); each rule
    is its truth box. No glyph is dropped: a name no code carries raises
G2  coordinates: truth px = sp * dpi / 72.27 / 65536 (synth's k), page from the top-left corner, page size the
    truth's width_px x height_px; the PDF is written by inkdrill.pdfwrite's own writer (ToUnicode from its glyph
    names), nothing re-implemented here
G3  the check: --check renders each PDF at the truth's dpi with pdftoppm (if installed) and reports the share of
    clean.pgm's ink within 1 px of the render's ink and the other way, per page and over the set (two rasterisers
    differ by half a pixel: set1 p0001 exact overlap 0.74, within 1 px 0.993 and 0.9999)

Standard library only (pdftoppm for --check only).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from inkdrill import pdfwrite as W     # noqa: E402
from inkdrill import synth as S        # noqa: E402
from inkdrill import vf as VF          # noqa: E402

PT = 65536


class Born(object):
    """what pdfwrite.write reads of a page: ops, width, height (sp)"""
    def __init__(self, ops, width, height):
        self.ops, self.width, self.height = ops, width, height


class Codes(object):
    """(tfm, size sp, glyph name) -> code, through synth's own naming (Outlines.glyph), so the name read back is the
    name truth holds"""
    def __init__(self, dpi):
        self.ol, self.rev = S.Outlines(dpi), {}

    def code(self, tfm, size, name):
        key = (tfm, size)
        if key not in self.rev:
            f = _Font(tfm, size)
            v = VF.load(tfm, size)
            codes = sorted(v.raw) if v else self._codes(tfm)
            rev = {}
            for c in codes:
                try: nm = self.ol.glyph(f, c)[1]
                except (KeyError, ValueError, IndexError, AttributeError): continue   # a code with no name
                rev.setdefault(nm, c)
            self.rev[key] = rev
        rev = self.rev[key]
        if name not in rev: raise ValueError("%s at %s sp: no code is named %r" % (tfm, size, name))
        return rev[name]

    def _codes(self, tfm):
        prog, names = self.ol._font(tfm)
        return range(len(names)) if names else sorted(prog.encoding)


class _Font(object):
    def __init__(self, name, size): self.name, self.size = name, size


def ops_of(truth, codes):
    """G1, G2: pdfwrite's ops ('char', FontRef, code, h, v) and ('rule', h, v_bottom, w, ht) in sp"""
    k = truth["page"]["dpi"] / 72.27 / PT
    sp = lambda px: int(round(px / k))
    ops = []
    for g in truth["glyphs"]:
        size = int(round(g["size_pt"] * PT))
        code = codes.code(g["font"], size, g["name"])
        h, v = sp(g["origin_px"][0]), sp(g["origin_px"][1])
        vfont = VF.load(g["font"], size)
        if vfont is None:
            ops.append(("char", W.FontRef.get(g["font"], size), code, h, v))
            continue
        chars, rules = vfont.packet(code)
        if rules: raise ValueError("%s code %d draws a rule" % (g["font"], code))
        for bn, bs, c, dh, dv in chars: ops.append(("char", W.FontRef.get(bn, bs), c, h + dh, v + dv))
    for r in truth["rules"]:
        x0, y0, x1, y1 = r["box_px"]
        ops.append(("rule", sp(x0), sp(y1), sp(x1) - sp(x0), sp(y1) - sp(y0)))
    return ops, sp(truth["page"]["width_px"]), sp(truth["page"]["height_px"])


def born(setdir, outdir):
    codes, n = None, 0
    for p in sorted(os.listdir(setdir)):
        tp = os.path.join(setdir, p, "truth.json")
        if not os.path.isfile(tp): continue
        with open(tp, encoding="utf-8") as fh: truth = json.load(fh)
        if codes is None: codes = Codes(truth["page"]["dpi"])
        ops, w, h = ops_of(truth, codes)
        os.makedirs(os.path.join(outdir, p), exist_ok=True)
        W.write([Born(ops, w, h)], os.path.join(outdir, p, p + ".pdf"))
        n += 1
        print("%s glyphs %d rules %d chars %d" % (p, len(truth["glyphs"]), len(truth["rules"]),
                                                  sum(1 for o in ops if o[0] == "char")))
    return n


def _pgm(path):
    with open(path, "rb") as fh: d = fh.read()
    parts, i = [], 0
    while len(parts) < 4:
        while d[i:i + 1].isspace(): i += 1
        if d[i:i + 1] == b"#":
            while d[i:i + 1] not in (b"\n", b""): i += 1
            continue
        j = i
        while not d[j:j + 1].isspace(): j += 1
        parts.append(d[i:j]); i = j
    w, h, mx = int(parts[1]), int(parts[2]), int(parts[3])
    i += 1
    return w, h, d[i:i + w * h * (2 if mx > 255 else 1)]


def check(setdir, outdir, tmp):
    """G3: ink agreement between the born PDF's render and clean.pgm, at the truth's dpi"""
    tot = [0, 0, 0, 0]
    for p in sorted(os.listdir(outdir)):
        pdf = os.path.join(outdir, p, p + ".pdf")
        if not os.path.isfile(pdf): continue
        with open(os.path.join(setdir, p, "truth.json"), encoding="utf-8") as fh: dpi = json.load(fh)["page"]["dpi"]
        stem = os.path.join(tmp, p)
        subprocess.run(["pdftoppm", "-gray", "-r", str(dpi), "-singlefile", pdf, stem], check=True)
        w, h, a = _pgm(stem + ".pgm")
        cw, ch, b = _pgm(os.path.join(setdir, p, "clean.pgm"))
        os.remove(stem + ".pgm")
        R = set(y * cw + x for y in range(min(h, ch)) for x in range(min(w, cw)) if a[y * w + x] < 128)
        C = set(i for i, x in enumerate(b) if x < 128)
        near = lambda Z: set(i + dy * cw + dx for i in Z for dy in (-1, 0, 1) for dx in (-1, 0, 1))
        both, cl, rn = len(C & near(R)), len(C), len(R)
        rb = len(R & near(C))
        tot[0] += both; tot[1] += cl; tot[2] += rb; tot[3] += rn
        print("%s size %dx%d vs %dx%d clean within 1px %.4f render within 1px %.4f" % (
            p, w, h, cw, ch, both / max(cl, 1), rb / max(rn, 1)))
    print("ALL clean within 1px %.4f render within 1px %.4f" % (tot[0] / max(tot[1], 1), tot[2] / max(tot[3], 1)))


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        sys.stderr.write("usage: bornsynth.py SETDIR OUTDIR [--check]\n")
        return 2
    if "--check" in argv:
        check(args[0], args[1], os.environ.get("TMPDIR", args[1]))
        return 0
    print("pages %d" % born(args[0], args[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
