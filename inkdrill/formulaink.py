"""A formula's readings against its image, by ink (T-0179; drillgroup contracts/patentme-ink.md).

pdfdrill sets each reading of a PatentME formula (`mathml`: latex_cleaned, `p2t`: pix2text) as one page of a batch
PDF and puts the patent's own image, its labels covered white, on the same page of `images-clean.pdf`. This module
compares them page by page and writes one row per formula and source.
A batch whose rows.tsv has a `sources` column (T-0181: born displays read by author, mathpix, ours and
blob2tex) names its readings there instead, one <src>.pdf each.

The rule (G1-G4), in `residual`; `build/inkcmp-formula` (c/formula/formula.c) is the same rule in C and is held
equal to this one, string for string, by tests/test_formulaink.py:

- G1 ink is a grey value below 128; both pages are cropped to their ink box. A page with no ink has no residual.
- G2 the reading (rendered at twice the image's resolution) is scaled to the image's ink HEIGHT, its aspect kept:
  a box average, ink where at least half of the box is.
- G3 each pixel column is a set of rows. Dynamic time warping over the columns of the two, inside a band of 25 % of
  the longer width plus the difference of the widths; a cell costs the ink of either column that is not within TOL
  rows of the other column's ink or of its two neighbours'.
- G4 residual = the path's cost / (ink of the image + ink of the scaled reading); 0 is identical ink.
- G5 plus SCALE_WEIGHT * |ln(s / SCALE)|, s the factor G2 scaled the reading by (image ink height / reading ink
  height) and SCALE = 0.5, the two resolutions' ratio: a reading set at the image's type size costs nothing more.
  HEURISTIC (audit-numerical-efficiency's class): a prior on type size, not a measure of ink.

Why elastic: a whole-box fit scored a planted wrong formula worse than the right one in only 189 of 200 test images
(94.5 %), because a producer's spacing and display style cost the right reading as much as a wrong symbol. Aligning
columns, as im2latex's image match does (Deng et al. 2017), takes 190 of 200 and halves the medians (structure-exact
pix2text readings 0.283 -> 0.076; the rest 0.463 -> 0.203), measured 2026-11-29 on the 1,000 T-0176 test images.

Why G5: 190 of 200 was a lucky sample. Over all 1,000 test images, each against a seeded random other row's
MathML reading (5 seeds, 5,000 pairs; pdfdrill-51's k4-label images of 2026-11-30), elastic alone scores the planted
formula worse in 94.06 %. In 9 of 15 failures inspected the planted formula needed an extreme rescale (s 0.14 to
5.5; right readings: median 0.51, 5-95 % 0.34-0.87): a one-line formula blown up four times matched a three-storey
image at 0.05. The weight was chosen on half the images, split by image name, and tested on the other half:
93.32 -> 95.22 % (fit 0.10) and 94.76 -> 95.96 % (fit 0.20); 0.15 lies between them.
"""
from __future__ import annotations

import argparse
import csv
import math
import os
import re
import subprocess
import sys
import tempfile

TOL = 2
SCALE = 0.5            # G5: the image's resolution over the reading's (300 / 600 dpi): same type size, s = 0.5
SCALE_WEIGHT = 0.15    # G5: chosen on held-out images (see the module docstring)
SOURCES = ("mathml", "p2t")
COMPARED = ("ok", "missing_glyph")       # a page that holds the reading's ink (contracts/patentme-ink.md)
INKCMP_FORMULA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "build", "inkcmp-formula")


def read_pgm(data: bytes, at: int = 0):
    """one binary PGM (P5, maxval 255) from `data` at offset `at`: ((w, h, pixels), next offset), or (None, at) at
    the end of the stream"""
    parts, i = [], at
    while len(parts) < 4:
        while i < len(data) and data[i:i + 1].isspace():
            i += 1
        if i >= len(data):
            if parts:
                raise ValueError("truncated PGM header")
            return None, i
        if data[i:i + 1] == b"#":
            i = data.index(b"\n", i) + 1
            continue
        j = i
        while j < len(data) and not data[j:j + 1].isspace():
            j += 1
        parts.append(data[i:j])
        i = j
    if parts[0] != b"P5" or parts[3] != b"255":
        raise ValueError("not an 8-bit binary PGM")
    w, h = int(parts[1]), int(parts[2])
    i += 1
    if len(data) < i + w * h:
        raise ValueError("truncated PGM raster")
    return (w, h, data[i:i + w * h]), i + w * h


def ink_of(w: int, h: int, px: bytes) -> list:
    """G1: rows of booleans"""
    return [[px[y * w + x] < 128 for x in range(w)] for y in range(h)]


def cropped(m: list) -> list | None:
    """G1: the ink box; None without ink"""
    ys = [y for y, r in enumerate(m) if any(r)]
    if not ys:
        return None
    xs = [x for r in m for x, v in enumerate(r) if v]
    return [r[min(xs):max(xs) + 1] for r in m[ys[0]:ys[-1] + 1]]


def resample(m: list, W: int, H: int) -> list:
    """G2: box average of m onto W x H, ink where at least half"""
    h, w = len(m), len(m[0])
    sx, sy = w / W, h / H
    out = []
    for Y in range(H):
        y0 = int(Y * sy)
        y1 = min(max(y0 + 1, int((Y + 1) * sy)), h)
        row = []
        for X in range(W):
            x0 = int(X * sx)
            x1 = min(max(x0 + 1, int((X + 1) * sx)), w)
            n = (y1 - y0) * (x1 - x0)
            s = sum(m[y][x] for y in range(y0, y1) for x in range(x0, x1))
            row.append(n > 0 and 2 * s >= n)
        out.append(row)
    return out


def _columns(m: list) -> list:
    H = len(m)
    return [sum(1 << y for y in range(H) if m[y][x]) for x in range(len(m[0]))]


def _dilated(cols: list, H: int) -> list:
    full = (1 << H) - 1
    v = []
    for c in cols:
        d = c
        for k in range(1, TOL + 1):
            d |= (c << k) | (c >> k)
        v.append(d & full)
    return [v[i] | (v[i - 1] if i else 0) | (v[i + 1] if i + 1 < len(v) else 0) for i in range(len(v))]


def elastic(A: list, R: list) -> float:
    """G3, G4: A and R of the same height"""
    H = len(A)
    a, b = _columns(A), _columns(R)
    da, db = _dilated(a, H), _dilated(b, H)
    n, m = len(a), len(b)
    band = int(0.25 * max(n, m)) + abs(n - m)
    INF = float("inf")
    prev = [INF] * (m + 1)
    prev[0] = 0
    for i in range(1, n + 1):
        cur = [INF] * (m + 1)
        mid = int(i * m / n)
        ai, dai = a[i - 1], da[i - 1]
        for j in range(max(1, mid - band), min(m, mid + band) + 1):
            c = (ai & ~db[j - 1]).bit_count() + (b[j - 1] & ~dai).bit_count()
            cur[j] = min(prev[j - 1], prev[j], cur[j - 1]) + c
        prev = cur
    ink = sum(x.bit_count() for x in a) + sum(x.bit_count() for x in b)
    return prev[m] / max(1, ink)


def residual(image: tuple, reading: tuple) -> float | None:
    """the residual of one reading page (w, h, pixels; twice the image's resolution) against its image page; None
    where either has no ink"""
    A, R = cropped(ink_of(*image)), cropped(ink_of(*reading))
    if A is None or R is None:
        return None
    H = len(A)
    return elastic(A, resample(R, max(1, round(len(R[0]) * H / len(R))), H)) + scale_term(H, len(R))


def scale_term(h_image: int, h_reading: int) -> float:
    """G5: SCALE_WEIGHT * |ln(s / SCALE)|, s the factor G2 scales the reading by"""
    return SCALE_WEIGHT * abs(math.log(h_image / h_reading / SCALE))


def fmt(v: float | None) -> str:
    """the output form both implementations share"""
    return "NA" if v is None else "%.4f" % v


def render(pdf: str, dpi: int, out: str) -> None:
    """every page of `pdf` as one concatenated PGM stream"""
    subprocess.run(["gs", "-q", "-dNOPAUSE", "-dBATCH", "-dSAFER", "-sDEVICE=pgmraw", "-r%d" % dpi,
                    "-sOutputFile=" + out, pdf], check=True, stdout=subprocess.DEVNULL)


class BatchError(Exception):
    """a batch the C program refused (its pages differ, or a PGM is malformed): the batch and the program's reason"""


def sources(rows: list, batch: str = "") -> tuple:
    """the batch's readings, in order: the rows' `sources` column (a comma list, one value on every row; T-0181's born
    displays: author,mathpix,ours,blob2tex), else SOURCES, PatentME's mathml and p2t. Each names <src>.pdf and the
    <src>_status and <src>_reason columns"""
    got = {r.get("sources") or "" for r in rows}
    if got <= {""}:
        return SOURCES
    if len(got) != 1:
        raise BatchError("%s: the sources column differs between rows: %s" % (os.path.basename(os.path.normpath(batch)), sorted(got)))
    out = tuple(s.strip() for s in got.pop().split(","))
    if not all(re.fullmatch(r"[A-Za-z0-9_-]+", s) for s in out) or len(set(out)) != len(out):
        raise BatchError("%s: sources must be distinct names of letters, digits, _ and -: %s" % (os.path.basename(os.path.normpath(batch)), ",".join(out)))
    return out


def batch_rows(batch: str, work: str, binary: str = INKCMP_FORMULA) -> list:
    """one dict per formula and source of one batch folder (contracts/patentme-ink.md): the rows.tsv key and status,
    and the residual where the page was compared"""
    with open(os.path.join(batch, "rows.tsv"), encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh, delimiter="\t"))
    srcs = sources(rows, batch)
    streams = [os.path.join(work, "images.pgm")] + [os.path.join(work, s + ".pgm") for s in srcs]
    render(os.path.join(batch, "images-clean.pdf"), 300, streams[0])
    for s, out in zip(srcs, streams[1:]):
        render(os.path.join(batch, s + ".pdf"), 600, out)
    p = subprocess.run([binary] + streams, capture_output=True, text=True)
    if p.returncode:
        raise BatchError("%s: %s" % (os.path.basename(os.path.normpath(batch)), p.stderr.strip()))
    got = {}
    for line in p.stdout.splitlines():
        f = line.split()
        got[int(f[0])] = dict(zip(srcs, f[1:]))
    if len(got) != len(rows):
        raise ValueError("%s: %d pages, %d rows" % (batch, len(got), len(rows)))
    out = []
    for r in rows:
        for s in srcs:
            status = r[s + "_status"]
            v = got[int(r["page"])][s] if status in COMPARED else "NA"
            out.append({"batch": os.path.basename(os.path.normpath(batch)), "page": r["page"], "img_name": r["img_name"],
                        "source": s, "status": status, "reason": r[s + "_reason"], "face": r.get("face", ""),
                        "residual": v})
    return out


FIELDS = ("batch", "page", "img_name", "source", "status", "reason", "face", "residual")
PREAMBLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "formula_preamble.tex")


def image_pgm(path: str, out: str) -> None:
    """one image as an 8-bit PGM at 300 dpi: a PDF rendered by ghostscript (its first page); any other raster
    (TIFF, PNG, PGM) read pixel for pixel, as pdfdrill places a PatentME TIFF at 0.24 bp per pixel"""
    if path.lower().endswith(".pdf"):
        subprocess.run(["gs", "-q", "-dNOPAUSE", "-dBATCH", "-dSAFER", "-sDEVICE=pgmraw", "-r300", "-dFirstPage=1",
                        "-dLastPage=1", "-sOutputFile=" + out, path], check=True, stdout=subprocess.DEVNULL)
    else:
        subprocess.run(["magick", path + "[0]", "-alpha", "remove", "-colorspace", "Gray", "-depth", "8",
                        "pgm:" + out], check=True)


def reading_tex(latex: str, face: str = "times", inline: bool = False) -> str:
    """one formula as pdfdrill's patentme_tables sets it: $\\displaystyle ...$ for a display, $...$ inline,
    \\patcourier before it for a Courier image"""
    inner = ("$%s$" if inline else "$\\displaystyle %s$") % latex
    if face == "courier":
        inner = "\\patcourier" + inner
    with open(PREAMBLE, encoding="utf-8") as fh:
        pre = fh.read()
    return pre + "\\begin{document}\n\\begin{patrow}" + inner + "\\end{patrow}\n\\end{document}\n"


def one(image: str, latex: str, face: str = "times", inline: bool = False, binary: str = INKCMP_FORMULA):
    """the one-item call: (residual, None) or (None, reason) for one image and one LaTeX string"""
    with tempfile.TemporaryDirectory(prefix="inkcmp-formula-") as w:
        img = os.path.join(w, "img.pgm")
        image_pgm(image, img)
        with open(os.path.join(w, "r.tex"), "w", encoding="utf-8") as fh:
            fh.write(reading_tex(latex, face, inline))
        p = subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error", "r.tex"],
                           cwd=w, capture_output=True, text=True, errors="replace")
        if p.returncode or not os.path.exists(os.path.join(w, "r.pdf")):
            err = next((ln[2:] for ln in p.stdout.splitlines() if ln.startswith("! ")), "pdflatex failed")
            return None, "not_compiled: " + err
        rd = os.path.join(w, "r.pgm")
        render(os.path.join(w, "r.pdf"), 600, rd)
        q = subprocess.run([binary, img, rd], capture_output=True, text=True)
        if q.returncode:
            raise BatchError("one: " + q.stderr.strip())
        v = q.stdout.split()[1]
        if v != "NA":
            return float(v), None
        rp = read_pgm(open(rd, "rb").read())[0]
        return None, "empty_rendering" if cropped(ink_of(*rp)) is None else "empty_image"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="inkcmp-formula",
                                 description="each batch folder's readings against its images, by ink: one row per "
                                             "formula and source (contracts/patentme-ink.md); or, with --image and "
                                             "--latex, one formula against one image: its residual on stdout, or "
                                             "NA and the reason")
    ap.add_argument("batch", nargs="*", help="a batch-NNNN folder of pdfdrill's output")
    ap.add_argument("--out", help="the rows' TSV (default: stdout)")
    ap.add_argument("--image", help="one item: the image (TIFF, PNG or PGM at 300 dpi, or a PDF)")
    ap.add_argument("--latex", help="one item: the formula's LaTeX, without $")
    ap.add_argument("--face", choices=("times", "courier"), default="times", help="one item: the image's face")
    ap.add_argument("--inline", action="store_true", help="one item: set in text style, as an inline row")
    a = ap.parse_args(argv)
    if not os.path.exists(INKCMP_FORMULA):
        print("inkcmp-formula: %s is not built (run make)" % INKCMP_FORMULA, file=sys.stderr)
        return 2
    if (a.image is None) != (a.latex is None) or (a.image is not None) == bool(a.batch):
        ap.error("give batch folders, or --image and --latex")
    if a.image is not None:
        if not os.path.exists(a.image):
            print("inkcmp-formula: no image %s" % a.image, file=sys.stderr)
            return 2
        v, why = one(a.image, a.latex, a.face, a.inline)
        print("%.4f" % v if why is None else "NA " + why)
        return 0
    fh = open(a.out, "w", encoding="utf-8", newline="") if a.out else sys.stdout
    w = csv.DictWriter(fh, FIELDS, delimiter="\t", lineterminator="\n")
    w.writeheader()
    n = compared = 0
    failed = []
    for b in a.batch:                 # a refused batch is named with the C program's reason; the others still run
        with tempfile.TemporaryDirectory(prefix="inkcmp-formula-") as work:
            try:
                rows = batch_rows(b, work)
            except BatchError as e:
                print("inkcmp-formula: refused %s" % e, file=sys.stderr)
                failed.append(b)
                continue
            for row in rows:
                w.writerow(row)
                n += 1
                compared += row["residual"] != "NA"
    if a.out:
        fh.close()
    print("inkcmp-formula: %d batches, %d rows, %d compared, %d refused" % (len(a.batch), n, compared, len(failed)),
          file=sys.stderr)
    return 3 if failed else 0
