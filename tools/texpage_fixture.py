"""texpage_fixture.py -- record the boxes TeX ships for hand-written reading lines in the scan judge's own group
document (judge.compile_lines: its preamble, standalone class, colour marks), the fixture tests/test_texpage.py reads.

Run once with pdflatex on PATH; it rewrites tests/fixtures/texpage-shipped.txt and
texpage-shipped.pdf (pdfTeX's own pages). Two additions to the preamble, both
changing nothing pdfTeX writes: \\tracingoutput (the shipped boxes in the log), and one font name per TFM in the
fonts' first page (judge.HOLD names them all \\inkf, which makes the log ambiguous).

    python3 tools/texpage_fixture.py
"""
from __future__ import annotations

import os
import re
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from inkdrill import judge as J  # noqa: E402

OUT = os.path.join(ROOT, "tests", "fixtures", "texpage-shipped.txt")
PDF = os.path.join(ROOT, "tests", "fixtures", "texpage-shipped.pdf")
TRACE = (r"\tracingonline=0 \tracingoutput=1 \showboxbreadth=1000000 \showboxdepth=1000000 "
         r"\makeatletter\def\inkpro#1{\expandafter\font\csname inkf@#1\endcsname=#1 "
         r"\expandafter\inkfirst\csname inkf@#1\endcsname}\makeatother")

#: hand-written lines: each names what it is there for
LINES = [
    "A short line.",                                    # the smallest page: one word group
    "The office’s affluent flow, Mr. X. said; “Größe”.",  # ligatures, kerns, quotes, sentence space
    "Furthermore, for any \\(p \\geq 1\\), we have \\(x_{i}^{2}\\).",  # inline maths: colour marks, script boxes
    "\\(\\frac{a}{b}\\) starts the line",               # maths first: the line's height from a fraction
    "ends with maths \\(\\sum_{i=1}^{n} x_{i}\\)",      # maths last, a big operator in text style
    "Typische Fehler mit kleinen Abmessungen",          # German text
    "a line ending in a space ",                        # a final space becomes the paragraph's penalty
    "yjgq descenders only",                             # depth larger than the maths axis offset
    "x",                                                # one character
    "  two blanks before the line",                     # blanks before the paragraph are vertical mode: none set
    "\\[ y \\]",                                        # a display: empty lines, baselineskip glue both sides
    "\\[ x=\\frac{a+b}{c_{1}} \\]",                     # a display fraction
    "\\[ \\sum_{k=1}^{n} \\frac{\\frac{a_{k}}{b}}{z^{k}} \\]",  # taller than the baselineskip: lineskip above
    "\\[ f(x) = \\int_{0}^{\\infty} e^{-t} \\]",           # a display with nolimits scripts
    "This line is long enough to be wider than the output routine's hsize of 345 points, so the page box widens.",
]


def main() -> int:
    wd = os.path.join(ROOT, "work", "run-files", "texpage-fixture")
    os.makedirs(wd, exist_ok=True)
    os.environ["max_print_line"] = "1000000"            # one node per log line: TeX wraps at 79 otherwise
    pdf, failed, dropped = J.compile_lines(LINES, [10] * len(LINES), TRACE, wd)
    if failed or dropped:
        print("TeX refused", failed, dropped); return 1
    log = open(os.path.join(wd, "lines.log"), encoding="latin-1").read()
    pages = log.split("Completed box being shipped out")[1:]
    if len(pages) != len(LINES) + 1:
        print("pages", len(pages), "lines", len(LINES)); return 1
    out = []
    for src, blk in zip(LINES, pages[1:]):            # the first page is the fonts' page
        rows = blk.split("\n")[1:]
        end = next(k for k, r in enumerate(rows) if not r.startswith(("\\", ".")))
        out.append("%% " + src + "\n" + "\n".join(rows[:end]))
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    shutil.copyfile(pdf, PDF)                          # pdfTeX's pages: the render oracle of tests/test_pdfwrite.py
    print("%d pages -> %s" % (len(LINES), OUT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
