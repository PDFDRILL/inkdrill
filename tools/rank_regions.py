"""What is left in the judge: the formula regions a reading's text agrees on that are still not exact, their findings
by class, and the regions each class alone holds back.

    python3 tools/rank_regions.py --runs <dir> --sets <set dir> ... [--column mathpix]

<dir> holds judge outputs as <dir>/<set name>/<page>-<column>/judge.out, or the folders <set name>-<tag> beside
it as the gate runner writes them (--runs prof/bars means prof/<set>-bars). <set dir>: a board set (page folders
with <column>.lines.json). The owner's private documents are never read.

A region is a formula line (judge.is_formula) of the reading. Its text agrees when every pair has one character on
both sides (a page glyph without Unicode, U+FFFD, counts as unknown, not as another character) and nothing on the
line is unpaired. Each finding of such a line takes the first class that applies:
  piece        a built-up delimiter piece, or a CMEX/MTEX/txex glyph
  overstrike   a combining mark (\\vec, a negation slash, accents)
  placement    a pair more than judge.PLACE off its place
  style        the reader's face choice (a style finding)
  non-TeX      a page font TeX has no copy of (not MathTime)
  maths face   a maths letter's face differs (S2)
  line size    most of the line's pairs flagged
  shape        the rest: same character, same face, a TeX font
plus rules, the line's R lines.
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from inkdrill import judge as J  # noqa: E402

PRIVATE = ("9027b2a8b957", "scan-20260723-1130", "scan_20260530_213608")   # the owner's private documents: never read
PIECE = re.compile(r"&#x23[9a][0-9a-f];")
OVER = {"&#x20d7;", "&#x338;", "&#x302;", "&#x303;", "&#x304;", "&#x307;", "&#x308;", "&#x20d1;"}
TEXFONT = re.compile(r"^(CM|LM|SF|EC|TC|MSAM|MSBM|EU[FSRE]|rsfs|LASY|txs|txex|txtt|txbtt|rtx|rntx|ntx|NewTX|zpl|pxsy|"
                     r"TeXGyre|Nimbus|URW|StandardSym|LinLibertine|LinBiolinum|LibertineMath|DejaVu|SourceSans|HFBR|"
                     r"SFBM|LMMath|LatinModernMath|Utopia|t1x|lmmi|lmsy|lmex|rm-lm|F\d+$|Type3)")


#: font names an obfuscation prefix may hide: the prefix is cut only before one, so MinionPro keeps its Minion
KNOWN = (r"Times|CM|MT|RMT|Helvetica|Arial|Symbol|Zapf|Nimbus|LM|Courier|Palatino|Minion|Myriad|Optima|Lin|SF|EC|"
         r"MS[AB]M|EU|Euler|BL|TeX")


def bare(font: str) -> str:
    """a font name without its subset tag and an obfuscation prefix: one to five groups of six letters (an upper,
    five lower) before a known font name (HkdspqLpfnkjKhtxrsTimes-Italic, QjvvnhCMR10)"""
    return re.sub(r"^(?:[A-Z][a-z]{5}){1,5}(?=(?:%s))" % KNOWN, "", font.split("+")[-1])


def family(font: str) -> str:
    return re.sub(r"[-,].*|\d+$", "", font)


def agrees(pairs: list, unpaired: int) -> bool:
    """one character on both sides of every pair (U+FFFD on the page: unknown), nothing unpaired"""
    return bool(pairs) and not unpaired and all(J.one_character(p[2], p[3]) or p[2] == "&#xfffd;" for p in pairs)


def classify(p: list, found_on_line: int, pairs_on_line: int) -> str:
    """one finding's class (a G line split on blanks)"""
    ch, sa, sb, fa, place, kind = p[2], p[9], p[10], bare(p[11]), float(p[16]), p[-1]
    if PIECE.fullmatch(ch) or re.search(r"CMEX|MathExt|txex|MTEX", fa):
        return "piece"
    if ch in OVER:
        return "overstrike"
    if abs(place) > J.PLACE:
        return "placement"
    if kind == "s":
        return "style (reader)"
    if not TEXFONT.match(fa) and not re.search(J.MATHTIME, fa):
        return "non-TeX font"
    if sa != sb:
        return "maths face"
    if found_on_line >= max(4, 0.6 * pairs_on_line):
        return "line size"
    return "shape"


def out_path(runs: str, sname: str, key: str) -> str | None:
    for p in (os.path.join(runs, sname, key, "judge.out"),
              os.path.join(os.path.dirname(runs), sname + "-" + os.path.basename(runs), key, "judge.out")):
        if os.path.exists(p):
            return p
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--runs", required=True)
    ap.add_argument("--sets", nargs="+", required=True)
    ap.add_argument("--column", default="mathpix")
    a = ap.parse_args(argv)
    cls, held, fonts = collections.Counter(), collections.Counter(), collections.Counter()
    pages, split = collections.defaultdict(collections.Counter), collections.defaultdict(collections.Counter)
    agree = exact = 0
    for setdir in a.sets:
        sname = os.path.basename(setdir.rstrip("/"))
        for d in sorted(glob.glob(os.path.join(setdir, "*/"))):
            page = os.path.basename(d.rstrip("/"))
            if any(x in page for x in PRIVATE):
                continue
            key = page + "-" + a.column
            f, lj = out_path(a.runs, sname, key), os.path.join(d, a.column + ".lines.json")
            if not f or not os.path.exists(lj):
                continue
            t = open(f, errors="replace").read()
            m = re.search(r"^# page (\d+)", t, re.M)
            if not m or "scan route" in t:
                continue
            doc = json.load(open(lj))
            pg = next((q for q in doc["pages"] if q.get("page") == int(m[1])), None) or doc["pages"][int(m[1]) - 1]
            G, U, R = collections.defaultdict(list), collections.Counter(), collections.Counter()
            for ln in t.splitlines():
                p = ln.split()
                if p and p[0] in ("G", "U", "R") and p[1].startswith("L"):
                    i = int(p[1][1:])
                    if p[0] == "G":
                        G[i].append(p)
                    elif p[0] == "U":
                        U[i] += 1
                    else:
                        R[i] += 1
            for i, ln in enumerate(J.leaves(pg)):
                if not J.is_formula(ln) or not agrees(G.get(i, []), U[i]):
                    continue
                agree += 1
                found = [p for p in G[i] if p[-1] in ("g", "s")]
                c = collections.Counter({"rules": R[i]} if R[i] else {})
                for p in found:
                    k = classify(p, len(found), len(G[i]))
                    c[k] += 1
                    if k == "non-TeX font":
                        fonts[family(bare(p[11]))] += 1
                    if k in ("shape", "placement"):
                        split[k][family(bare(p[11]))] += 1
                if not c:
                    exact += 1
                    continue
                for k, n in c.items():
                    cls[k] += n
                    pages[k][page] += n
                if len(c) == 1:
                    held[next(iter(c))] += 1
    print("column", a.column, "| text-agreeing formula regions", agree, "exact", exact, "not exact", agree - exact)
    for k, n in cls.most_common():
        print("  %-15s %5d findings, %3d regions held back by it alone; top: %s"
              % (k, n, held[k], ", ".join("%s %d" % kv for kv in pages[k].most_common(4))))
    print("non-TeX fonts:", ", ".join("%s %d" % kv for kv in fonts.most_common(10)))
    for k in ("shape", "placement"):
        print("%s by page font:" % k, ", ".join("%s %d" % kv for kv in split[k].most_common(12)))
    print("pages per class:")
    for k, n in cls.most_common():
        print("  %s: %s" % (k, ", ".join("%s %d" % kv for kv in pages[k].most_common())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
