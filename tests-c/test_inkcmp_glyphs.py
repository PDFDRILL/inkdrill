#!/usr/bin/env python3
"""inkcmp glyphs (inkcmp/CONTRACT.md unit 5, glyph-raster route): glyph outlines from font programs, rasterised at a
page origin, scored per pair. Standard library only. Four oracles, none of them a recorded output:

G1 the Type 1 half equals U9 (inkdrill type1 -> charstring -> scan) pixel for pixel, over every glyph of TeX fonts
   (cmr10: hint replacement; cmsy10; utmr8a: seac accents), at fractional origins, upright, rotated and sheared.
   Python's raster is painted into a page; C rasterises the same glyph and is paired against that page's ink: xor 0.
G2 the CFF half: pdflatex embeds Type 1, Ghostscript's pdfwrite re-embeds the same fonts as Type 1C; every glyph read
   from the CFF must rasterise exactly as read from the Type 1 (two parsers, two charstring languages, one outline).
G3 the score: xor, solid and largest piece of two DIFFERENT glyphs equal judge.score() on the Python rasters' XOR.
G4 both sides of each refusal: a missing glyph, an unloaded font, the page side without a page, a candidate list.
G5 the hole counts `inkcmp glyphs` reports per side equal U9's nest() (HOLE regions of at least the minimum area) on
   the Python raster of every glyph of cmr10 and cmbx10, at minimum areas 1 and 3 (the judge's), and the two differ.
G6 the TrueType half: a font written here glyph by glyph (a square with a hole, a ring of quadratics with no point on
   the curve, a composite of both moved and scaled), each raster against its own formula; by number and by `post`
   name; and each refusal: a name two glyphs carry, an entry cut short, a composite that holds itself, is placed by
   points, or is 64 parts of 64 parts and so on. No glyph is drawn wrong instead.
G7 the TrueType half on a real font (short coordinates, repeated flags, accented composites): each letter of a page
   XeTeX sets in it, drawn from the embedded program, against poppler's own ink of that page: no more than 4 solid.
R1 `inkcmp rules` equals judge.rule_pixels (the Python it replaces) on a real page with fractions, overlines and a
   radical, rendered at 400 dpi, with its glyph quads as cover, sampled at 1x and from an 8x render.
Skips (prints SKIP) without kpsewhich and the TeX fonts (G1, G3), or pdflatex, gs and mutool (G2).
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from inkdrill import charstring, judge, nest, raster, scan, type1  # noqa: E402

INKCMP = ROOT / "build" / "inkcmp"
CELL = 160


def kpse(name):
    if not shutil.which("kpsewhich"):
        return None
    p = subprocess.run(["kpsewhich", name], capture_output=True, text=True).stdout.strip()
    return p or None


def glyphs(job):
    p = subprocess.run([str(INKCMP), "glyphs"], input="\n".join(job + ["end"]) + "\n", capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return p.stdout.splitlines()


def py_mask(ft, name, m, X, Y, x0, y0, w, h):
    """U9's raster of a glyph in a window, with the transform inkcmp glyphs documents"""
    F = ft.font_matrix
    g = charstring.outline(ft, name)

    def tf(u, v):
        fu = u * F[0] + v * F[2] + F[4]
        fv = u * F[1] + v * F[3] + F[5]
        return (X + fu * m[0] + fv * m[2] - x0, Y + fu * m[1] + fv * m[3] - y0)
    return scan.rasterize(scan.flatten(g.contours, tf), w, h).data


def side(fid, name, m, X, Y):
    return f"{fid} {name} {m[0]!r} {m[1]!r} {m[2]!r} {m[3]!r} {X!r} {Y!r}"


def test_G1_type1_equals_u9(tmp):
    s = 10 * 400 / 72
    mats = [((s, 0.0, 0.0, -s), (0.3125, 0.71875)), ((0.7 * s, 0.0, 0.0, -0.7 * s), (0.8, 0.05)),
            ((0.0, -s, -s, 0.0), (0.5, 0.25)), ((s, 0.0, 0.21 * s, -s), (0.1, 0.9))]
    cases = 0
    for fi, fname in enumerate(("cmr10.pfb", "cmsy10.pfb", "utmr8a.pfb")):
        path = kpse(fname)
        assert path, fname
        ft = type1.load(path)
        names = sorted(ft.charstrings)
        place = [(n, m) for k, (m, fr) in enumerate(mats) for n in (names if k < 2 else names[::7])]
        cols = 40
        W, H = cols * CELL, ((len(place) + cols - 1) // cols) * CELL
        page = bytearray(b"\xff" * (W * H))
        job = ["INKGLYPHS1", f"font 0 {path}", f"page {tmp}/g1-{fi}.pgm 128"]
        inked = 0
        for k, (n, m) in enumerate(place):
            x0, y0 = (k % cols) * CELL, (k // cols) * CELL
            fr = next(fr for mm, fr in mats if mm is m)
            X, Y = x0 + 60 + fr[0], y0 + 100 + fr[1]
            d = py_mask(ft, n, m, X, Y, x0, y0, CELL, CELL)
            if any(d):
                inked += 1
            for j in range(CELL):
                row = d[j * CELL:(j + 1) * CELL]
                if any(row):
                    for i in range(CELL):
                        if row[i]:
                            page[(y0 + j) * W + x0 + i] = 0
            job.append(f"pair {side(0, n, m, X, Y)} -1 - 0 0 0 0 0 0 {x0} {y0} {x0 + CELL} {y0 + CELL}")
        Path(f"{tmp}/g1-{fi}.pgm").write_bytes(b"P5\n%d %d\n255\n" % (W, H) + bytes(page))
        out = [l for l in glyphs(job) if l[:2] in ("P ", "O ")]
        assert len(out) == len(place)
        bad = [(n, r) for (n, _), r in zip(place, out) if " ".join(r.split()[:4]) != "P 0 0 0"]
        assert not bad, (fname, bad[:5])
        assert inked > 0.9 * len(place), (fname, inked, len(place))     # the oracle compares ink, not two blanks
        cases += len(place)
    return cases


def test_G2_cff_equals_type1(tmp):
    tex = r"""\documentclass{article}\usepackage[T1]{fontenc}\begin{document}
ABCDEFGHIJKLMNOPQRSTUVWXYZ abcdefghijklmnopqrstuvwxyz 0123456789 .,;:!?()[]-- fi fl ff ffi
\'e \`a \"o \^u \~n \c{c} \AA\ \ae\ \oe\ \ss\ \o\ \L
$\alpha\beta\gamma\int_0^\infty \sum_{i=1}^n x_i^2 \sqrt{y} \leq \partial\nabla\aleph \left(\frac{a}{b}\right)$
\[ \Biggl( \int\!\!\int \prod \bigcup \bigoplus \Biggr) \]
{\fontfamily{ptm}\selectfont Times ABCDEFGHIJKLMNOPQRSTUVWXYZ abcdefghijklmnopqrstuvwxyz \'e\`a\"o\^u\~n\c{c} \textit{italic Wxyz}}
\end{document}"""
    Path(f"{tmp}/t.tex").write_text(tex)
    subprocess.run(["pdflatex", "-interaction=batchmode", "t.tex"], cwd=tmp, capture_output=True)
    subprocess.run(["gs", "-q", "-dBATCH", "-dNOPAUSE", "-dSAFER", "-sDEVICE=pdfwrite", "-sOutputFile=t1c.pdf", "t.pdf"],
                   cwd=tmp, capture_output=True, check=True)
    for d, pdf in (("x1", "t.pdf"), ("x2", "t1c.pdf")):
        os.makedirs(f"{tmp}/{d}", exist_ok=True)
        subprocess.run(["mutool", "extract", f"../{pdf}"], cwd=f"{tmp}/{d}", capture_output=True)
    t1 = sorted(str(p) for p in Path(f"{tmp}/x1").glob("*.pfa"))
    cf = sorted(str(p) for p in Path(f"{tmp}/x2").glob("*.cff"))
    assert len(t1) >= 6 and len(cf) == len(t1), (len(t1), len(cf))
    files = t1 + cf
    by = {}
    for i, f in enumerate(files):
        by.setdefault(judge.font_name(f).split("+")[-1], {})["cff" if f.endswith(".cff") else "t1"] = i
    assert all(len(v) == 2 for v in by.values()), by
    job = ["INKGLYPHS1"] + [f"font {i} {f}" for i, f in enumerate(files)]
    names = []
    for base, d in sorted(by.items()):
        for n in sorted(type1.load(files[d["t1"]]).charstrings):
            if n == ".notdef":
                continue
            for size, (fx, fy) in ((10 * 400 / 72, (0.3125, 0.71875)), (24 * 400 / 72, (0.6, 0.2))):
                m = (size, 0.0, 0.0, -size)
                job.append(f"pair {side(d['cff'], n, m, 100 + fx, 300 + fy)} {side(d['t1'], n, m, 100 + fx, 300 + fy)} 0 0 400 450")
                names.append((base, n))
    out = glyphs(job)
    assert sum(l.startswith("font ") and " ok " in l for l in out) == len(files)
    res = [l for l in out if l[:2] in ("P ", "O ")]
    bad = [(b, r) for b, r in zip(names, res) if " ".join(r.split()[:4]) != "P 0 0 0"]
    assert not bad, bad[:5]
    assert len(names) > 300
    return len(names)


def test_G3_score_equals_judge_score(tmp):
    ft = type1.load(kpse("cmr10.pfb"))
    path = kpse("cmr10.pfb")
    s = 10 * 400 / 72
    m = (s, 0.0, 0.0, -s)
    pairs = [("a", "o"), ("e", "c"), ("l", "one"), ("n", "u"), ("O", "Q"), ("i", "j"), ("comma", "period"), ("B", "B")]
    W = H = 120
    job = ["INKGLYPHS1", f"font 0 {path}", f"page {tmp}/g3.pgm 128"]
    page = bytearray(b"\xff" * (W * H * len(pairs)))
    want = []
    for k, (a, b) in enumerate(pairs):
        y0 = k * H
        X, Y = 40.375, y0 + 80.625
        da = py_mask(ft, a, m, X, Y, 0, y0, W, H)
        db = py_mask(ft, b, m, X + (0.5 if a == b else 0), Y, 0, y0, W, H)
        for j in range(H):
            for i in range(W):
                if da[j * W + i]:
                    page[(y0 + j) * W + i] = 0
        diff = {(i, j) for j in range(H) for i in range(W) if bool(da[j * W + i]) != bool(db[j * W + i])}
        want.append("P %d %d %d" % judge.score(diff))
        job.append(f"pair -1 - 0 0 0 0 0 0 {side(0, b, m, X + (0.5 if a == b else 0), Y)} 0 {y0} {W} {y0 + H}")
    Path(f"{tmp}/g3.pgm").write_bytes(b"P5\n%d %d\n255\n" % (W, H * len(pairs)) + bytes(page))
    got = [" ".join(l.split()[:4]) for l in glyphs(job) if l[:2] in ("P ", "O ")]
    assert got == want, list(zip(pairs, got, want))
    assert all(int(w.split()[1]) > 0 for w in want)            # every case has a residual to score
    assert any(int(w.split()[2]) >= judge.THRESHOLD for w in want) and any(int(w.split()[2]) < judge.THRESHOLD for w in want)
    return len(pairs)


def test_G4_refusals_both_sides(tmp):
    r10, sy = kpse("cmr10.pfb"), kpse("cmsy10.pfb")
    s = 10 * 400 / 72
    m = f"{s!r} 0 0 {-s!r}"
    Path(f"{tmp}/bad.pfa").write_bytes(b"%!PS-AdobeFont-1.0: nothing\n")
    Path(f"{tmp}/g4.pgm").write_bytes(b"P5\n200 200\n255\n" + b"\xff" * 40000)
    out = glyphs(["INKGLYPHS1", f"font 0 {r10}", f"font 1 {sy}", f"font 2 {tmp}/bad.pfa",
                  f"pair 0 a {m} 50.5 120.5 0 a {m} 50.5 120.5 0 0 200 200",           # accepted: equal glyphs
                  f"pair 0 nosuchglyph {m} 50.5 120.5 0 a {m} 50.5 120.5 0 0 200 200",  # refused: no glyph (A)
                  f"pair 0 a {m} 50.5 120.5 2 a {m} 50.5 120.5 0 0 200 200",            # refused: font not loaded (B)
                  f"pair -1 - 0 0 0 0 0 0 0 a {m} 50.5 120.5 0 0 200 200",              # refused: no page yet
                  f"pair 1,0 a {m} 50.5 120.5 0 a {m} 50.5 120.5 0 0 200 200",          # candidates: cmsy10 has no a
                  f"pair 1 a {m} 50.5 120.5 0 a {m} 50.5 120.5 0 0 200 200"])           # refused without the list
    assert out[0].startswith("font 0 ok CMR10") and out[1].startswith("font 1 ok CMSY10"), out[:2]
    assert out[2].startswith("font 2 fail"), out[2]
    res = [l for l in out if l[:2] in ("P ", "O ")]
    res = [" ".join(r.split()[:4]) if r.startswith("P ") else r for r in res]
    assert res[0] == "P 0 0 0" and res[1].startswith("O A") and res[2].startswith("O B"), res
    assert res[3].startswith("O A") and res[4] == "P 0 0 0" and res[5].startswith("O A"), res
    out = glyphs(["INKGLYPHS1", f"font 0 {r10}", f"page {tmp}/g4.pgm 128",
                  f"pair -1 - 0 0 0 0 0 0 0 a {m} 50.5 120.5 0 0 200 200"])        # accepted: a white page
    p = [l for l in out if l[:2] in ("P ", "O ")][0].split()
    assert p[0] == "P" and int(p[1]) > 100, p                      # the glyph's whole ink is residual
    return 8


def test_G5_holes_equal_nest(tmp):
    cases, differ = 0, 0
    Path(f"{tmp}/white.pgm").write_bytes(b"P5\n%d %d\n255\n" % (CELL, CELL) + b"\xff" * (CELL * CELL))
    for fname in ("cmr10.pfb", "cmbx10.pfb"):
        path = kpse(fname)
        ft = type1.load(path)
        for size in (10 * 400 / 72, 6 * 400 / 72):
            m = (size, 0.0, 0.0, -size)
            names = sorted(ft.charstrings)
            for hmin in (1, 3):
                job = ["INKGLYPHS1", f"font 0 {path}", f"page {tmp}/white.pgm 128", f"holes {hmin}"]
                want = []
                for n in names:
                    X, Y = 50.3125, 110.71875
                    d = py_mask(ft, n, m, X, Y, 0, 0, CELL, CELL)
                    ns = nest.nest(raster.InkMask(bytes(255 if v else 0 for v in d), CELL, CELL))
                    want.append(sum(1 for r in ns.regions.values() if r.kind is nest.Kind.HOLE and r.area >= hmin))
                    job.append(f"pair {side(0, n, m, X, Y)} -1 - 0 0 0 0 0 0 0 0 {CELL} {CELL}")
                got = [int(l.split()[4]) for l in glyphs(job) if l.startswith("P ")]
                assert got == want, (fname, size, hmin, [(n, a, b) for n, a, b in zip(names, got, want) if a != b][:5])
                cases += len(names)
                if hmin == 1:
                    one = got
                else:
                    differ += sum(a != b for a, b in zip(one, got))
    assert differ > 0, "the minimum area changes some count (pinholes exist at 6 pt)"
    return cases


def ttf(glyphs_, names):
    """a TrueType program, unitsPerEm 1000, of raw glyf entries; `names`: per glyph a standard index or a string"""
    import struct
    glyf, loca = b"", [0]
    for g in glyphs_:
        glyf += g + b"\0" * (len(g) % 2)
        loca.append(len(glyf) // 2)
    own = [n for n in names if isinstance(n, str)]
    idx = [n if isinstance(n, int) else 258 + own.index(n) for n in names]
    post = struct.pack(">IIhhIIIII", 0x20000, 0, 0, 0, 0, 0, 0, 0, 0) + struct.pack(">H%dH" % len(idx), len(idx), *idx)
    post += b"".join(bytes([len(n)]) + n.encode() for n in own)
    tabs = {b"head": struct.pack(">IIIIHHQQhhhhHHhhh", 0x10000, 0, 0, 0x5F0F3CF5, 0, 1000, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
            b"maxp": struct.pack(">IH", 0x10000, len(glyphs_)), b"loca": struct.pack(">%dH" % len(loca), *loca),
            b"glyf": glyf, b"post": post}
    at, head, body = 12 + 16 * len(tabs), struct.pack(">IHHHH", 0x10000, len(tabs), 0, 0, 0), b""
    for k, v in sorted(tabs.items()):
        head += k + struct.pack(">III", 0, at + len(body), len(v))
        body += v + b"\0" * (-len(v) % 4)
    return head + body


def simple(contours):
    """a glyf entry of contours [(x, y, on), ...], every coordinate a word"""
    import struct
    pts = [p for c in contours for p in c]
    ends, n = [], 0
    for c in contours:
        n += len(c)
        ends.append(n - 1)
    out = struct.pack(">hhhhh", len(contours), 0, 0, 0, 0) + struct.pack(">%dH" % len(ends), *ends) + b"\0\0"
    out += bytes(p[2] for p in pts)
    for axis in (0, 1):
        v = 0
        for p in pts:
            out += struct.pack(">h", p[axis] - v)
            v = p[axis]
    return out


def test_G6_truetype(tmp):
    import struct
    box = lambda a, z: [(a, a, 1), (a, z, 1), (z, z, 1), (z, a, 1)]
    square = simple([box(0, 600), box(200, 400)[::-1]])
    ring = simple([[(500, 0, 0), (500, 500, 0), (0, 500, 0), (0, 0, 0)]])          # no point on the curve
    part = lambda flags, g, *v: struct.pack(">HH" + "h" * len(v), flags, g, *v)
    both = struct.pack(">hhhhh", -1, 0, 0, 0, 0) + part(0x23, 1, 100, 50) + part(0x0B, 2, 700, 0, 8192)   # the ring at half size
    byte = struct.pack(">hhhhhHHbb", -1, 0, 0, 0, 0, 0x02, 1, -100, 50)                  # the offset in single bytes
    loop = struct.pack(">hhhhh", -1, 0, 0, 0, 0) + part(0x03, 6, 0, 0)
    points = struct.pack(">hhhhh", -1, 0, 0, 0, 0) + part(0x01, 1, 0, 0)
    heap = lambda g: struct.pack(">hhhhh", -1, 0, 0, 0, 0) + part(0x23, g, 0, 0) * 63 + part(0x03, g, 0, 0)   # 64 parts
    font = ttf([b"", square, ring, both, b"", square[:-5], loop, points, square, square, byte,
                heap(1), heap(11), heap(12), heap(13)],
               [0, 36, "ring", "both", 3, "cut", "loop", "points", "twice", "twice", "byte", "h1", "h2", "h3", "h4"])
    Path(f"{tmp}/g6.ttf").write_bytes(font)
    s, X, Y, N = 0.1, 10.25, 90.25, 130                     # 1 unit = 0.1 px: the em is 100 px

    def in_square(u, v):
        return 0 <= u < 600 and 0 <= v < 600 and not (200 <= u < 400 and 200 <= v < 400)

    def in_ring(u, v):
        """between the parabolas: four quadratics from side middle to side middle, controls in the corners"""
        u, v = abs(u - 250) / 250, abs(v - 250) / 250
        return u <= 1 and v <= 1 and (1 - u) ** 0.5 + (1 - v) ** 0.5 >= 1

    def page(inside):
        rows = []
        for y in range(N):
            for x in range(N):
                u, v = (x + 0.5 - X) / s, (Y - y - 0.5) / s
                rows.append(0 if inside(u, v) else 255)
        Path(f"{tmp}/g6.pgm").write_bytes(b"P5\n%d %d\n255\n" % (N, N) + bytes(rows))

    def run(name):
        m = (100.0, 0.0, 0.0, -100.0)
        out = glyphs(["INKGLYPHS1", f"font 0 {tmp}/g6.ttf", f"page {tmp}/g6.pgm 128",
                      f"pair -1 - 0 0 0 0 0 0 {side(0, name, m, X, Y)} 0 0 {N} {N}"])
        assert out[0] == "font 0 ok TrueType", out
        return out[1].split()
    n = 0
    for inside, names in ((in_square, ("1", "A")), (in_ring, ("2", "ring")), (lambda u, v: False, ("4", "space")),
                          (lambda u, v: in_square(u - 100, v - 50) or in_ring(2 * (u - 700), 2 * v), ("3", "both")),
                          (lambda u, v: in_square(u + 100, v - 50), ("10", "byte"))):
        page(inside)
        for name in names:
            got = run(name)
            # a curve is flattened to 0.25 px (scan.py's rule): single edge pixels may differ, no solid one
            assert got[0] == "P" and int(got[1]) <= (8 if "ring" in names or "both" in names else 0) and got[2] == "0", (name, got)
            n += 1
    for name in ("5", "cut", "6", "loop", "7", "points", "twice", "h3", "h4", "15", "B"):
        assert run(name)[:2] == ["O", "B"], (name, run(name))
        n += 1
    page(in_square)
    assert run("8")[:2] == ["P", "0"], "a doubled name leaves the number"
    for k in range(0, len(font), 7):                        # cut anywhere: refused or drawn, never a crash
        Path(f"{tmp}/cut.ttf").write_bytes(font[:k])
        glyphs(["INKGLYPHS1", f"font 0 {tmp}/cut.ttf", f"page {tmp}/g6.pgm 128"]
               + [f"pair -1 - 0 0 0 0 0 0 {side(0, str(g), (100.0, 0.0, 0.0, -100.0), X, Y)} 0 0 {N} {N}" for g in range(11)])
        n += 1
    return n


def test_G7_truetype_equals_poppler(tmp):
    text = ("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789?!()[]@"
            "\u00c0\u00c7\u00c9\u00ca\u00d1\u00d6\u00dc\u00e0\u00e7\u00e9\u00ea\u00f1\u00f6\u00fc\u00df\u00a7")
    d = os.path.join(tmp, "g7")
    os.makedirs(d)
    Path(f"{d}/p.tex").write_text("\\documentclass{article}\\usepackage{fontspec}\\setmainfont{Quattrocento-Regular.ttf}"
                                  "\\pagestyle{empty}\\begin{document}\\raggedright\\fontsize{17}{40}\\selectfont "
                                  + " ".join("\\mbox{%s}\\hskip 24pt " % c for c in text) + "\\end{document}", encoding="utf-8")
    subprocess.run(["xelatex", "-no-shell-escape", "-interaction=nonstopmode", "p.tex"], cwd=d, capture_output=True, check=True)
    pdf, S = f"{d}/p.pdf", judge.S
    spec = judge.Spec(pdf, 1, 1, d + "/spec", d + "/fonts")
    fonts = judge.Fonts(pdf, d + "/fonts", 0, extract=False, truetype=True)
    judge.pgm_write(d + "/a.pgm", *judge.pgm(pdf, 1, judge.DPI))
    gl = spec.traced(1, judge.trace(pdf, 1, 1, spec.trace_text)[1])
    assert len(gl) == len(text) and len(fonts.tt) == 1, (len(gl), fonts.tt)
    jobs = []
    for g in gl:
        X, Y, m = g[2] * S + judge.OX, g[3] * S + judge.OY, tuple(v * S for v in g[5])
        jobs.append((None, (fonts.find(g[4]), g[1], m, X, Y),
                     (int(X - .2 * m[0]), int(Y - 1.2 * m[0]), int(X + 1.2 * m[0]), int(Y + .4 * m[0]))))
    got, _ = judge.glyph_job([fonts], jobs, d + "/a.pgm")
    for g, v in zip(gl, got):
        assert not isinstance(v, str) and v[1] <= 4, (g[0], v)
    return len(got)


def test_R1_rules_equal_python(tmp):
    tex = r"""\documentclass[12pt]{article}\pagestyle{empty}\begin{document}
Text $\frac{a+b}{c}$ and $\overline{xy} + \sqrt{z+1}$ then $\underline{u} \frac{1}{2}$.
\[ \frac{\overline{A} + B}{\sqrt{C^2 + D^2}} = \overline{\overline{E}} \]
A rule \rule{3cm}{0.4pt} and a thick one \rule{1cm}{3pt} and text.
A frame \fbox{\rule{0pt}{1cm}boxed words} (J5: its top and bottom edges, in C and Python alike).
\end{document}"""
    Path(f"{tmp}/r.tex").write_text(tex)
    subprocess.run(["pdflatex", "-interaction=batchmode", "r.tex"], cwd=tmp, capture_output=True)
    pdf = f"{tmp}/r.pdf"
    cs = judge.chars(pdf, 1, 1)[0]
    S = judge.S
    quads = [(c[3] * S - 1, c[4] * S - 1, c[5] * S + 1, c[6] * S + 1) for c in cs]
    cases = 0
    for up in (1, 8):
        w, h, g = judge.pgm(pdf, 1, 400 * up)
        f = f"{tmp}/r{up}.pgm"
        judge.pgm_write(f, w, h, g)
        x0, y0 = int(min(c[3] for c in cs) * S) - 40, int(min(c[4] for c in cs) * S) - 40
        x1, y1 = int(max(c[5] for c in cs) * S) + 40, int(max(c[6] for c in cs) * S) + 40
        for k, (region, qs) in enumerate((((x0, y0, x1, y1), quads), ((x0, y0, x1, y1), quads[::2]),
                                          ((0, 0, w // up - 1, (y0 + y1) // 2), []))):
            ref_a, _ = judge.rule_pixels((w, h, g, 0, 0), (8, 8, b"\xff" * 64), up, qs, [], region)
            got = judge.rules_job([((f, judge.INK, up, 0, 0), qs, region)], tmp)[0]
            assert got == ref_a, (up, k, len(got), len(ref_a))
            cases += 1
            if k == 0:
                assert len(ref_a) >= 8, len(ref_a)          # the page's rules are found, the frame's two edges too
    # strokes at the limits of what counts (judge.rule_components: width, height, their ratio), each size once
    w, h, sizes = 900, 400, [(a, b) for b in range(1, 11) for a in (4, 5, 6, 7, 8, 9, 12, 15, 16, 17, 20, 24, 27, 30)]
    g = bytearray(b"\xff" * (w * h))
    for n, (a, b) in enumerate(sizes):
        x, y = 20 + 60 * (n % 14), 20 + 36 * (n // 14)
        for k in range(b):
            g[(y + k) * w + x:(y + k) * w + x + a] = bytes(a)
    judge.pgm_write(f"{tmp}/s.pgm", w, h, bytes(g))
    region = (0, 0, w - 1, h - 1)
    ref_a, _ = judge.rule_pixels((w, h, bytes(g), 0, 0), (8, 8, b"\xff" * 64), 1, [], [], region)
    got = judge.rules_job([((f"{tmp}/s.pgm", judge.INK, 1, 0, 0), [], region)], tmp)[0]
    assert got == ref_a, ("limits", len(got), len(ref_a))
    assert 20 < len(ref_a) < len(sizes) - 20, len(ref_a)    # some sizes count and some do not
    return cases + 1


if __name__ == "__main__":
    have_tex = all(kpse(f) for f in ("cmr10.pfb", "cmsy10.pfb", "utmr8a.pfb"))
    have_tools = all(shutil.which(t) for t in ("pdflatex", "gs", "mutool"))
    have_xetex = bool(kpse("Quattrocento-Regular.ttf")) and all(shutil.which(t) for t in ("xelatex", "mutool", "pdftoppm"))
    with tempfile.TemporaryDirectory(prefix="inkcmp-glyphs-", dir=os.environ.get("TMPDIR")) as tmp:
        for name, f in sorted((k, v) for k, v in globals().items() if k.startswith("test_")):
            need_tools = name.startswith(("test_G2", "test_R1"))
            if not have_tex or (need_tools and not have_tools):
                print("test_inkcmp_glyphs %s: SKIP (needs the TeX Type 1 fonts%s)" % (
                    name[5:], ", pdflatex, gs and mutool" if need_tools else ""))
                continue
            if name.startswith("test_G7") and not have_xetex:
                print("test_inkcmp_glyphs %s: SKIP (needs xelatex, Quattrocento, mutool and pdftoppm)" % name[5:])
                continue
            print("test_inkcmp_glyphs %s: ok (%d cases)" % (name[5:], f(tmp)))
