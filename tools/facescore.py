#!/usr/bin/env python3
"""facescore.py -- score a reader binary on faceset1: per route (scan, born) and face, the display edit total,
exact displays, missed displays and false displays against the TeX-box truth (coordinator 2026-12-29, for the
pdfreader release report). The measure is c7's faceset1 scorer, committed. ALGORITHM.md has the five lines.

    python3 tools/facescore.py READER OUT [--set DIR] [--routes scan,born] [--faces newtx,...]
                               [--scan-args "..."] [--born-args "..."] [--timeout S]

READER is run once per page as `READER [args] page.pdf` in OUT/<route>/<face>-<page>/, with HOME, PATH and TMPDIR
only. Written: OUT/displays.tsv (one row per truth display), OUT/summary.tsv (printed too).

G1  every truth display of every page gets exactly one row; a display with nothing read scores the length of its
    normalised truth and counts as missed, so a reader cannot lower its total by reading less
G2  a reader maths line belongs to a truth display when its region centre lies in the display's box widened by
    SLACK_PT on each side; the lines of one display are joined top first
G3  the edit is the character edit distance after c7's normalisation (norm): spaces, &, \\\\, \\tag{..}, \\[ \\] and
    the aligned wrapper are dropped on both sides; exact means an edit of 0
G4  a reader maths line whose centre lies in no widened truth box is one false display
G5  a page whose reader leaves no lines.json and no JSON on stdout is a failed page: its displays are missed
G6  the scan route reads scan.pgm wrapped as an image-only PDF at the truth's own dpi (175), no resampling
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from inkdrill import pnmio            # noqa: E402
from inkdrill import rtscore as RT    # noqa: E402
from inkdrill import version          # noqa: E402

SLACK_PT = 5 * 72.0 / 175             # c7's 5 px at faceset1's 175 dpi, held in pt so another dpi keeps it
ROUTES = ("scan", "born")
NORM = re.compile(r"\\begin\{aligned\}|\\end\{aligned\}|\\\[|\\\]|\\\\|&|\\tag\{[^}]*\}|\s")
DEFAULT_SET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "work", "run-files", "faceset1")


def norm(t):
    """G3: c7's normalisation"""
    return NORM.sub("", t or "")


def edit(a, b):
    """G3: character edit distance (insert, delete, substitute, each 1)"""
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def pdf_of_pgm(path, dpi):
    """G6: an image-only one-page PDF holding the 8-bit PGM at `dpi` (Flate, DeviceGray), as bytes"""
    img = pnmio.read_pnm(path, dpi=dpi)
    w, h = img.width, img.height
    pw, ph = w * 72.0 / dpi, h * 72.0 / dpi
    data = zlib.compress(img.gray, 6)
    content = ("q %.4f 0 0 %.4f 0 0 cm /Im0 Do Q" % (pw, ph)).encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.4f %.4f] /Resources << /XObject << /Im0 5 0 R >> >> "
             "/Contents 4 0 R >>" % (pw, ph)).encode(),
            b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
            b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray /BitsPerComponent 8 "
            b"/Filter /FlateDecode /Length %d >>\nstream\n" % (w, h, len(data)) + data + b"\nendstream"]
    out = bytearray(b"%PDF-1.4\n")
    offs = []
    for k, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % k + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)


def _json_of(text):
    """the first line of `text` that parses as a JSON object with pages, else None"""
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln.startswith("{"): continue
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if isinstance(d, dict) and "pages" in d: return d
    return None


def run_reader(cmd, pdf_name, d, timeout):
    """G5: (reading or None, exit code, seconds): READER run in folder d on pdf_name; its <stem>.lines.json if it
    wrote one, else a lines.json-shaped object on its stdout"""
    env = {"HOME": os.environ.get("HOME", ""), "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
           "TMPDIR": os.path.join(d, "tmp")}
    os.makedirs(env["TMPDIR"], exist_ok=True)
    t0 = time.time()
    with open(os.path.join(d, "stdout.txt"), "wb") as so, open(os.path.join(d, "stderr.txt"), "wb") as se:
        try:
            code = subprocess.call(cmd + [pdf_name], cwd=d, env=env, stdout=so, stderr=se, timeout=timeout)
        except subprocess.TimeoutExpired:
            code = -9
    secs = time.time() - t0
    stem = os.path.splitext(pdf_name)[0]
    lj = os.path.join(d, stem + ".lines.json")
    if os.path.exists(lj):
        try:
            with open(lj) as f:
                return json.load(f), code, secs
        except ValueError:
            return None, code, secs
    with open(os.path.join(d, "stdout.txt"), errors="replace") as f:
        return _json_of(f.read()), code, secs


def page_one(reading):
    """the reading's page 1 (born.pdf may hold two pages), else its first page, else None"""
    pages = (reading or {}).get("pages") or []
    for p in pages:
        if p.get("page") == 1: return p
    return pages[0] if pages else None


def maths_lines(page, dpi):
    """G2: [(centre x, centre y, top, text)] in truth px for every maths line with a region"""
    if page is None: return []
    s = dpi / RT.region_dpi(page)
    out = []
    for ln in page.get("lines", []):
        rg = ln.get("region")
        if ln.get("type") != "math" or not rg: continue
        x0, y0 = rg["top_left_x"] * s, rg["top_left_y"] * s
        x1, y1 = x0 + rg["width"] * s, y0 + rg["height"] * s
        out.append(((x0 + x1) / 2.0, (y0 + y1) / 2.0, y0, ln.get("text") or ""))
    return out


def score_page(truth, page):
    """G1-G4: ([(display index, edit, truth length, read length)], false displays)"""
    dpi = float(truth["page"]["dpi"])
    slack = SLACK_PT * dpi / 72.0
    ms = maths_lines(page, dpi)
    used = set()
    rows = []
    for i, F in enumerate(truth["formulas"]):
        x0, y0, x1, y1 = F["box_px"]
        mine = [k for k, m in enumerate(ms) if x0 - slack <= m[0] <= x1 + slack and y0 - slack <= m[1] <= y1 + slack]
        used.update(mine)
        got = "".join(norm(ms[k][3]) for k in sorted(mine, key=lambda k: ms[k][2]))
        tr = norm(F["latex"])
        rows.append((i, edit(tr, got), len(tr), len(got)))
    return rows, len(ms) - len(used)


def _pages(setdir, faces):
    """[(face, page name, page folder)] in face and name order"""
    out = []
    for face in faces:
        for d in sorted(glob.glob(os.path.join(setdir, face, "p[0-9]*"))):
            if os.path.exists(os.path.join(d, "truth.json")): out.append((face, os.path.basename(d), d))
    return out


def _input(route, src, d):
    """the PDF the reader gets, copied or written into d; its file name"""
    name = "page.pdf"
    if route == "born":
        with open(os.path.join(src, "born.pdf"), "rb") as f:
            data = f.read()
    else:
        with open(os.path.join(src, "truth.json")) as f:
            dpi = float(json.load(f)["page"]["dpi"])
        data = pdf_of_pgm(os.path.join(src, "scan.pgm"), dpi)
    with open(os.path.join(d, name), "wb") as f:
        f.write(data)
    return name


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()[:16]


SUM_HEAD = ["route", "face", "pages", "failed", "displays", "edits", "truth_chars", "exact", "missed", "false",
            "seconds_per_page"]


def summarise(rows, pages):
    """per (route, face) and (route, ALL): the summary rows in SUM_HEAD order. rows: (route, face, page, i, edit,
    tlen, rlen); pages: (route, face, page, failed, false, seconds)"""
    out = []
    for route in ROUTES:
        faces = sorted({p[1] for p in pages if p[0] == route})
        for face in faces + ["ALL"]:
            P = [p for p in pages if p[0] == route and (face == "ALL" or p[1] == face)]
            R = [r for r in rows if r[0] == route and (face == "ALL" or r[1] == face)]
            if not P: continue
            out.append([route, face, len(P), sum(p[3] for p in P), len(R), sum(r[4] for r in R),
                        sum(r[5] for r in R), sum(1 for r in R if r[4] == 0), sum(1 for r in R if r[6] == 0),
                        sum(p[4] for p in P), "%.2f" % (sum(p[5] for p in P) / len(P))])
    return out


def run(reader, out, setdir, routes, faces, args_of, timeout, log=sys.stderr):
    """read and score every page; (display rows, page rows)"""
    rows, pages = [], []
    for route in routes:
        for face, name, src in _pages(setdir, faces):
            d = os.path.join(out, route, face + "-" + name)
            os.makedirs(d, exist_ok=True)
            pdf = _input(route, src, d)
            reading, code, secs = run_reader([reader] + args_of[route], pdf, d, timeout)
            with open(os.path.join(src, "truth.json")) as f:
                truth = json.load(f)
            page = page_one(reading)
            sc, false = score_page(truth, page)
            pages.append((route, face, name, int(page is None), false, secs))
            rows += [(route, face, name) + r for r in sc]
            print("%s %s-%s exit=%d displays=%d edits=%d false=%d %.1fs" % (
                route, face, name, code, len(sc), sum(r[1] for r in sc), false, secs), file=log)
    return rows, pages


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("reader")
    ap.add_argument("out")
    ap.add_argument("--set", default=DEFAULT_SET)
    ap.add_argument("--routes", default="scan,born")
    ap.add_argument("--faces", default="newtx,libertinus,euler,fourier")
    ap.add_argument("--scan-args", default="")
    ap.add_argument("--born-args", default="")
    ap.add_argument("--timeout", type=float, default=600)
    a = ap.parse_args(argv)
    reader = os.path.abspath(a.reader) if os.path.exists(a.reader) else a.reader
    out = os.path.abspath(a.out)
    routes = [r for r in a.routes.split(",") if r]
    bad = [r for r in routes if r not in ROUTES]
    if bad: ap.error("unknown route %s (scan, born)" % ",".join(bad))
    faces = [f for f in a.faces.split(",") if f]
    if not _pages(a.set, faces): ap.error("no faceset pages under %s" % a.set)
    os.makedirs(out, exist_ok=True)
    rows, pages = run(reader, out, os.path.abspath(a.set), routes, faces,
                      {"scan": a.scan_args.split(), "born": a.born_args.split()}, a.timeout)
    head = ["# facescore: inkdrill %s; reader %s sha256 %s; scan-args [%s]; born-args [%s]; set %s" % (
        version.resolve()[:7], reader, _sha(reader) if os.path.exists(reader) else "-", a.scan_args, a.born_args,
        os.path.abspath(a.set))]
    with open(os.path.join(out, "displays.tsv"), "w") as f:
        f.write("\n".join(head + ["\t".join(["route", "face", "page", "display", "edit", "truth_chars",
                                             "read_chars"])] + ["\t".join(map(str, r)) for r in rows]) + "\n")
    summ = head + ["\t".join(SUM_HEAD)] + ["\t".join(map(str, r)) for r in summarise(rows, pages)]
    with open(os.path.join(out, "summary.tsv"), "w") as f:
        f.write("\n".join(summ) + "\n")
    print("\n".join(summ))
    return 0


if __name__ == "__main__":
    sys.exit(main())
