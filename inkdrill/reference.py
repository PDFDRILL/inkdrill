"""reference.py -- a compiled reference (Gemini's LaTeX for a scan, compiled) judged against the scan, page by page,
beside MathPix's reading of the same page (`inkcmp-reference`; process: drillgroup
knowledge/coordinator/gemini-scan-reference.md, owner 2026-12-23).

    inkcmp-reference <scan.pdf> <reference.pdf> [--mathpix lines.json] [--pdfreader lines.json] [--work DIR]

Why this way (the rule-6 experiment, work/run-files/gref, 2026-12-23, outside scan lib:6a995d2cb923 p1): the reference
is not read again by a reader -- a reader's own errors would be charged to it -- and not re-set: its OWN ink is the
rendered side. But its lines are not the scan's lines (another page geometry, and Gemini may reflow), and one page map
from the reference's text block onto the scan's put MathPix's own text, compiled, at 0.943 (line breaks kept) and 0.975
(reflowed) against MathPix's 0.148. So the scan's line geometry is the second reading's (MathPix's line regions, as the
board takes formula regions from MathPix: a segmentation input, not a grade), and the reference's glyphs are given to
those lines by TEXT alignment:
- the second reading's lines are set as the scan route sets them (verbatim where their LaTeX fails) and read back as
  characters; the reference page's characters likewise (mutool stext; NFKC, white space left out), so LaTeX spelling
  never counts, only what each side prints;
- the two streams are aligned (difflib, as the glyph route pairs); each reference glyph goes to the line of its partner,
  an unaligned one to the line of the glyph before it;
- each line's snippet page is composed from the reference page itself: each run of its glyphs within one reference
  line is a form XObject clipped to that run, placed left to right with a word gap (COMPOSE_JS);
- the scan route judges it (scanjudge, `snippet`): the same instrument as MathPix's residual on the same page.
With MathPix's own text compiled as the reference, this gives 0.147820 (breaks kept) and 0.148501 (reflowed) against
MathPix's 0.147820.

The positive control (a born page against itself, outside lib:0002b8363d48 pp 1-3) does NOT read ~0, and cannot: 0.0997,
0.0949, 0.1095 against MathPix's 0.0990, 0.1051, 0.1137. Nearly all of it is holes on the PAGE side: the route renders
the page at 300 dpi, where small counters fill, and the snippet at SNIP_DPI (436 of p2's 446 "page 0 / set 1" findings
have their hole at 600 dpi). That floor is every reading's alike (holes 426 / 427 on p1). The rest, missing + invented
+ swaps, is 0.0066, 0.0057, 0.0047 of the components. At DPI 600 the floor goes (p2: 0.0044, holes 1; MathPix
0.0183) -- the scan route's DPI is a judge question, not this command's.

Per page: the reference's residual, MathPix's (the board's scan route on the same page), the CER of the reference's text
against MathPix's and against pdfreader's (a dinglehopper-style count: Levenshtein over the printed characters, white
space left out, over the other reading's length), and a verdict:
- counts: the reference's residual is at or below MathPix's (within TIE, the instrument's noise), and its text is that page's (CER against MathPix at most
  SAME_PAGE_CER);
- unchecked <why>: anything else -- no MathPix reading for the page, a higher residual, or "page-content-differs"
  (a swapped or foreign page: the reference does not print what MathPix read there).
Pages are paired by order; a reference with another page count is REFUSED (exit 2), never paired.

Bias, stated on every page line: the reference is cut along MathPix's lines, so "counts" leans toward pages MathPix
segmented well; a line MathPix left out leaves the reference's ink for it unplaced (missing, as for MathPix). The CER
against pdfreader's reading is the check on that (coordinator, 2026-12-23): a page where the reference agrees more with
pdfreader than with MathPix is the one to look at, and the ink decides.

Guarantees:
- G1 A page count mismatch is refused, with both counts, and nothing is judged.
- G2 MathPix's residual is the board's: `judge.judge(..., route="scan")`, the call `inkcmp-judge --route scan` makes.
- G3 The reference's text is never the verdict alone: "counts" needs the ink (residual) as well.
"""
from __future__ import annotations

import argparse
import difflib
import html
import json
import os
import re
import subprocess
import sys
import unicodedata

from . import judge as J, scanjudge as SJ

#: a page whose reference prints less than this share of what MathPix read there is another page's (a swap, a
#: page dropped or merged): measured, the same text compiled reads CER 0.003, a foreign page well above 0.5
SAME_PAGE_CER = 0.5
#: residuals this close are a tie, and a tie counts: the instrument's own noise, measured as the 95th percentile of
#: |reference - MathPix| where the reference is MathPix's own text compiled and REFLOWED (as Gemini's will be), on 20
#: outside scan pages of 11 documents, judged at DPI 300 (coordinator 2026-12-23; set: every unreserved, non-private,
#: non-heldout5 library scan with a MathPix page of 5+ lines, by lib id, its first such page and the next:
#: lib:0f7b764c8d26 1 4, lib:23119429cc94 5 6, lib:27a4342aeb1e 2 16, lib:512ef92aeb49 5 6, lib:651638b87560 2 3,
#: lib:92a6ffefe874 2 3, lib:9fda3a82f9d1 2 3, lib:b24048edce12 2 3, lib:bc9e5bd67b4f 1 3, lib:d8e9c89eed6a 1,
#: lib:ebb6df9a6ae2 12; lib:ddb472e5680a is the same pages as lib:bc9e5bd67b4f and left out, lib:ebb6df9a6ae2 p11
#: has no ink to count). p50 0.0036, p90 0.0325, p95 0.0483, max 0.0567; with line breaks kept p95 0.0250 (18
#: pages). It was 0.01 from one born document, where the page against itself came out 0.0007 above MathPix
TIE = 0.0483

COMPOSE_JS = r"""// spec: {"src", "page" (0-based), "pages": [{"w", "h", "runs": [{"box": [x0,y0,x1,y1] (user space, y up),
// "at": [x, y]}]}]}: each run a form XObject of the source page, clipped to its box
var spec = JSON.parse(read(scriptArgs[0]));
var src = new PDFDocument(spec.src);
var out = new PDFDocument();
var sp = src.findPage(spec.page);
var res = sp.getInheritable ? sp.getInheritable("Resources") : sp.get("Resources");
var cont = sp.get("Contents");
var buf = new Buffer();
// as bytes: an inline image's data is binary, and a string round trip breaks it (BI ... ID ... EI)
if (cont.isArray()) { for (var i = 0; i < cont.length; i++) { buf.writeBuffer(cont.get(i).readStream()); buf.write("\n"); } }
else buf.writeBuffer(cont.readStream());
var gres = out.graftObject(res);
var body = buf;
for (var n = 0; n < spec.pages.length; n++) {
  var P = spec.pages[n];
  var xo = out.newDictionary();
  var s = "";
  for (var k = 0; k < P.runs.length; k++) {
    var r = P.runs[k];
    var d = out.newDictionary();
    d.put("Type", out.newName("XObject")); d.put("Subtype", out.newName("Form"));
    var bb = out.newArray(); bb.push(r.box[0]); bb.push(r.box[1]); bb.push(r.box[2]); bb.push(r.box[3]);
    d.put("BBox", bb); d.put("Resources", gres);
    xo.put("F" + k, out.addStream(body, d));
    s += "q 1 0 0 1 " + (r.at[0] - r.box[0]) + " " + (r.at[1] - r.box[1]) + " cm /F" + k + " Do Q\n";
  }
  var rd = out.newDictionary(); rd.put("XObject", xo);
  out.insertPage(-1, out.addPage([0, 0, P.w, P.h], 0, rd, s));
}
out.save(scriptArgs[1]);
"""


def page_count(pdf: str) -> int:
    p = subprocess.run(["pdfinfo", pdf], capture_output=True, text=True, check=True).stdout
    return int(re.search(r"^Pages:\s+(\d+)", p, re.M)[1])


def printed(pdf: str, page: int) -> tuple[list, float]:
    """a page's printed characters in stext order, white space left out, NFKC: (char, x0, y0, x1, y1 (pt, y down), stext
    line, that line's bbox); and the page height"""
    st = subprocess.run(["mutool", "draw", "-F", "stext", "-o", "-", pdf, str(page)], capture_output=True, text=True,
                        check=True).stdout
    ph = float(re.search(r'<page id="page\d+" width="([\d.]+)" height="([\d.]+)"', st)[2])
    out = []
    for n, m in enumerate(re.finditer(r'<line bbox="([\d.\- ]+)"[^>]*>(.*?)</line>', st, re.S)):
        lb = tuple(map(float, m[1].split()))
        for c in re.finditer(r'<char c="(.*?)" quad="([\d.\- ]+)"', m[2]):
            q = list(map(float, c[2].split()))
            for k in unicodedata.normalize("NFKC", html.unescape(c[1])):
                if not k.isspace():
                    out.append((k, min(q[0::2]), min(q[1::2]), max(q[0::2]), max(q[1::2]), n, lb))
    return out, ph


def reading_stream(lines_json: str, pno: int, wd: str) -> tuple[list, list]:
    """a reading's page as the scan route sets it, read back: [(char, line)], and its leaves"""
    with open(lines_json, encoding="utf-8") as fh:
        doc = json.load(fh)
    pg = next((p for p in doc["pages"] if p.get("page") == pno), None)
    if pg is None:
        return [], []
    lv = J.leaves(pg)
    texts = [SJ.line_text(ln) for ln in lv]
    if not texts:
        return [], lv
    os.makedirs(wd, exist_ok=True)
    snip, got = J.compile_group([(texts, [10.0] * len(texts))], J.needs_preamble(doc), wd)   # NEEDS
    failed, _, bo = got[0]
    verb = {}
    redo = sorted(i for i in failed if lv[i].get("text", "").strip())
    if redo:
        vd = os.path.join(wd, "verbatim")
        os.makedirs(vd, exist_ok=True)
        vsnip, vgot = J.compile_group([([SJ.verbatim_tex(lv[i]["text"]) for i in redo], [10.0] * len(redo))], "", vd)
        for n, i in enumerate(redo):
            if n not in vgot[0][0]:
                verb[i] = (vsnip, vgot[0][2] + n + 1)
    out = []
    for i in range(len(lv)):
        if not isinstance(lv[i].get("region"), dict):
            continue
        src = verb.get(i) or (None if i in failed else (snip, bo + i + 1))
        if src and os.path.exists(src[0]):
            out += [(c[0], i) for c in printed(*src)[0]]
    return out, lv


def cer(got: str, ref: str) -> float:
    """Levenshtein distance / len(ref), characters"""
    if not ref:
        return 0.0 if not got else 1.0
    prev = list(range(len(ref) + 1))
    for i, x in enumerate(got, 1):
        cur = [i] + [0] * len(ref)
        for j, y in enumerate(ref, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y))
        prev = cur
    return prev[-1] / len(ref)


#: the second, out-of-order pass takes runs of at least this many characters: a lone letter matches anywhere
MIN_BLOCK = 3


def assign(rc: list, sc: list) -> list:
    """each reference glyph's line: its aligned partner's in the other stream, else the glyph before it's"""
    sm = difflib.SequenceMatcher(None, "".join(c[0] for c in rc), "".join(c[0] for c in sc), autojunk=False)
    line_of = [None] * len(rc)
    used = set()
    for a, b, n in sm.get_matching_blocks():
        for k in range(n):
            line_of[a + k] = sc[b + k][1]
            used.add(b + k)
    # a second pass, out of order: one alignment keeps both orders, and the two read a page in different orders where
    # a display has its number beside its first row (the reference: row 1, number, row 2; MathPix: the display, then
    # the number), a footnote or a column. Each unaligned block of the reference is matched against what the other
    # reading has left over, anywhere on the page (MIN_BLOCK characters together at least)
    rest = [k for k in range(len(sc)) if k not in used]
    k = 0
    while k < len(rc):
        if line_of[k] is not None:
            k += 1
            continue
        e = k
        while e < len(rc) and line_of[e] is None:
            e += 1
        left = [j for j in rest if j not in used]
        sm2 = difflib.SequenceMatcher(None, "".join(c[0] for c in rc[k:e]), "".join(sc[j][0] for j in left),
                                      autojunk=False)
        for a, b, n in sm2.get_matching_blocks():
            if n >= MIN_BLOCK:
                for t in range(n):
                    line_of[k + a + t] = sc[left[b + t]][1]
                    used.add(left[b + t])
        k = e
    last = next((x for x in line_of if x is not None), None)
    for k in range(len(rc)):
        if line_of[k] is None:
            line_of[k] = last
        else:
            last = line_of[k]
    return line_of


#: points between two runs set side by side that came from different reference lines (a wrap): a word gap
RUN_GAP = 3.0
#: a line whose scan region is taller than this many of the page's median line regions can hold rows stacked
STACK_LINES = 1.5


def stacked(runs: list) -> bool:
    """a later run below an earlier one and over it in x: rows of one display (aligned, cases, a matrix), not a
    sentence that wraps (a wrap's head starts left of where its tail began, and they do not overlap in x unless the
    scan's line is wider than the reference's)"""
    return any(b["y0"] >= a["y1"] - 0.5 and b["x0"] < a["x1"] and a["x0"] < b["x1"]
               for n, a in enumerate(runs) for b in runs[n + 1:])


def compose(rc: list, line_of: list, nlines: int, ph: float, tall: set = frozenset()) -> list:
    """per line, its snippet page: the runs of its glyphs within one reference line, left to right; or, for a line in
    `tall` whose runs stack, as they stand on the reference (rows of a display placed one above the other: set
    side by side they were 33 invented on the born page lib:0002b8363d48 p2 against itself)"""
    pages = []
    for i in range(nlines):
        runs = []
        for k in (k for k in range(len(rc)) if line_of[k] == i):
            c = rc[k]
            if runs and runs[-1]["row"] == c[5] and runs[-1]["last"] == k - 1:
                r = runs[-1]
                r.update(x0=min(r["x0"], c[1]), x1=max(r["x1"], c[3]), y0=min(r["y0"], c[2]), y1=max(r["y1"], c[4]),
                         last=k)
            else:
                runs.append({"row": c[5], "line": c[6], "last": k, "x0": c[1], "x1": c[3], "y0": min(c[2], c[6][1]),
                             "y1": max(c[4], c[6][3])})
        if i in tall and stacked(runs):
            x0, y0 = min(r["x0"] for r in runs), min(r["y0"] for r in runs)
            y1 = max(r["y1"] for r in runs)
            items = [{"box": [r["x0"] - 0.5, ph - r["y1"] - 1, r["x1"] + 0.5, ph - r["y0"] + 1],
                      "at": [2.0 + r["x0"] - x0 - 0.5, 2.0 + y1 - r["y1"] - 1]} for r in runs]
            pages.append({"w": max(r["x1"] for r in runs) - x0 + 5, "h": y1 - y0 + 6, "runs": items})
            continue
        x, items = 2.0, []
        h = max([r["y1"] - r["y0"] for r in runs] or [1.0]) + 4
        prev = None
        for r in runs:
            box = [r["x0"] - 0.5, ph - r["y1"] - 1, r["x1"] + 0.5, ph - r["y0"] + 1]
            if prev and abs(prev["line"][3] - r["line"][3]) < 1.0 and r["x0"] > prev["x1"]:
                # two runs of one reference row keep their distance (mutool cuts a row at a wide gap into two lines)
                x += r["x0"] - prev["x1"] - 1.0 - RUN_GAP
            items.append({"box": box, "at": [x, h - 3 - (r["y1"] - r["y0"])]})
            x += box[2] - box[0] + RUN_GAP
            prev = r
        pages.append({"w": max(x, 4.0), "h": h, "runs": items})
    return pages


def residual_of(text: str) -> float | None:
    m = re.search(r"^SCAN1 .* residual ([\d.]+)", text, re.M)
    return float(m[1]) if m else None


def page(scan: str, pno: int, ref: str, rpg: int, mathpix: str | None, pdfreader: str | None, wd: str) -> dict:
    """one page pair: its numbers and verdict"""
    os.makedirs(wd, exist_ok=True)
    rc, ph = printed(ref, rpg)
    rs = "".join(c[0] for c in rc)
    rec = {"page": pno, "reference_chars": len(rc)}
    if pdfreader:
        pc, _ = reading_stream(pdfreader, pno, os.path.join(wd, "pdfreader"))
        rec["cer_pdfreader"] = round(cer(rs, "".join(c[0] for c in pc)), 4) if pc else None
    mc, lv = reading_stream(mathpix, pno, os.path.join(wd, "mathpix-set")) if mathpix else ([], [])
    if not mc:
        rec["verdict"] = "unchecked no-second-reading"
        return rec
    rec["cer_mathpix"] = round(cer(rs, "".join(c[0] for c in mc)), 4)
    # MathPix's residual: the board's scan route on this page (G2)
    import io
    buf = io.StringIO()
    J.judge(scan, pno, mathpix, os.path.join(wd, "mathpix"), out=buf, route="scan")
    rec["residual_mathpix"] = residual_of(buf.getvalue())
    with open(os.path.join(wd, "mathpix.judge.out"), "w") as fh:
        fh.write(buf.getvalue())
    # the reference along MathPix's lines
    spec = os.path.join(wd, "compose.json")
    with open(spec, "w") as fh:
        hs = sorted(ln["region"]["height"] for ln in lv if isinstance(ln.get("region"), dict))
        tall = {i for i, ln in enumerate(lv) if isinstance(ln.get("region"), dict) and hs
                and ln["region"]["height"] > STACK_LINES * hs[len(hs) // 2]}
        json.dump({"src": os.path.abspath(ref), "page": rpg - 1,
                   "pages": compose(rc, assign(rc, mc), len(lv), ph, tall)}, fh)
    js = os.path.join(wd, "compose.js")
    with open(js, "w") as fh:
        fh.write(COMPOSE_JS)
    snip = os.path.join(wd, "reference-lines.pdf")
    subprocess.run(["mutool", "run", js, spec, snip], check=True, capture_output=True)
    buf = io.StringIO()
    J.judge(scan, pno, mathpix, os.path.join(wd, "reference"), out=buf, route="scan", snippet=snip)
    with open(os.path.join(wd, "reference.judge.out"), "w") as fh:
        fh.write(buf.getvalue())
    rec["residual"] = residual_of(buf.getvalue())
    if rec["cer_mathpix"] > SAME_PAGE_CER:
        rec["verdict"] = "unchecked page-content-differs"
    elif rec["residual"] is None or rec["residual_mathpix"] is None:
        rec["verdict"] = "unchecked no-residual"
    elif rec["residual"] <= rec["residual_mathpix"] + TIE:
        rec["verdict"] = "counts"
    else:
        rec["verdict"] = "unchecked above-mathpix"
    return rec


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="inkcmp-reference", description=__doc__.split("\n\n")[0])
    ap.add_argument("scan")
    ap.add_argument("reference")
    ap.add_argument("--mathpix", help="MathPix's lines.json of the scan (pages numbered as the scan's)")
    ap.add_argument("--pdfreader", help="pdfreader's lines.json of the scan, for its CER only")
    ap.add_argument("--work", default="reference-work")
    a = ap.parse_args(argv)
    n, m = page_count(a.scan), page_count(a.reference)
    if n != m:                                       # G1
        print(f"REFUSED pages: scan {n}, reference {m} (pages are paired by order; a page dropped, added or merged "
              f"cannot be paired)")
        return 2
    counts = 0
    for p in range(1, n + 1):
        rec = page(a.scan, p, a.reference, p, a.mathpix, a.pdfreader, os.path.join(a.work, f"page-{p}"))
        counts += rec["verdict"] == "counts"
        print("P %d residual %s mathpix %s cer_mathpix %s cer_pdfreader %s verdict %s" % (
            p, rec.get("residual", "-"), rec.get("residual_mathpix", "-"), rec.get("cer_mathpix", "-"),
            rec.get("cer_pdfreader", "-"), rec["verdict"]), flush=True)
    print(f"REFERENCE pages {n} counts {counts} unchecked {n - counts} (cut along MathPix's lines: 'counts' leans "
          f"toward pages MathPix segmented well)")
    return 0
