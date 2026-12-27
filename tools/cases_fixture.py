"""cases_fixture.py -- record TeX's \\showbox of grown delimiters and of amsmath cases, the fixture tests/test_cases.py
reads (texmath.var_delimiter, synth's cases box).

Run once with pdflatex on PATH; it rewrites tests/fixtures/cases-showbox.txt. The sources are written here, not taken
from any page: \\left\\{ around a strut of each height (every branch of §707-713: the small char, its successors, the
extensible brace with a middle, script size) and cases displays of two and three rows, tall and flat cells.

    python3 tools/cases_fixture.py             # CM: tests/fixtures/cases-showbox.txt
    python3 tools/cases_fixture.py mathptmx    # \\usepackage{mathptmx} (Times text): tests/fixtures/cases-mathptmx.txt
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "tests", "fixtures", "cases-showbox.txt")
PREAMBLE = r"\RequirePackage{fix-cm}\documentclass{article}\usepackage[T1]{fontenc}\usepackage{amsmath}"

#: (style, height pt, depth pt) of the strut \left\{ must cover
DELIMS = [("T", h, d) for h, d in ((1, 0), (5, 2), (8, 3), (10, 4), (14, 6), (18, 8), (22, 10), (26, 12), (30, 14),
                                    (40, 18), (55, 25), (80, 40), (2, 12))] + [("S", 8, 3), ("S", 20, 9), ("S", 6, 1)]
#: (2, 12): depth beyond the axis decides the size (§762's second branch); S 6+1: cmsy7's brace is too small and
#: cmsy10's suffices, so the search must go up a size (§707)
#: (left side, rows): each line names what it is there for
CASES = [
    ("f(x) =", [("1", "x > 0"), ("0", "x \\le 0")]),                        # two flat rows: the strut sets them
    ("g(n) =", [("n+1", "n < 3"), ("2n", "n = 3"), ("0", "\\mathrm{otherwise}")]),   # three rows, a text-like cell
    ("u(t) =", [("\\frac{a}{b}", "t \\in A"), ("x_{i}^{2}", "t > b")]),      # a tall cell beyond the strut
    ("F(y) =", [("\\sum_{k=1}^{n} a_{k}", "y \\ge 1"), ("\\frac{1}{y}", "y < 1"), ("y", "y = 0")]),   # text-style op
]


def main() -> int:
    global OUT, PREAMBLE
    if sys.argv[1:] == ["mathptmx"]:
        OUT = OUT.replace("cases-showbox", "cases-mathptmx")
        PREAMBLE = (PREAMBLE + r"\usepackage{mathptmx}"
                    + r"\AtBeginDocument{\setbox0\hbox{$x\sum\left\{x\right.\scriptstyle x\scriptscriptstyle x$ x}}")
    body = ["\\begin{document}\\showboxdepth=1000 \\showboxbreadth=100000 \\fontsize{10}{12}\\selectfont"]
    heads = []
    for style, h, d in DELIMS:
        st = "\\scriptstyle " if style == "S" else ""
        heads.append("L %s %d %d" % (style, h, d))
        body.append("\\setbox0\\hbox{$%s\\left\\{\\vrule height %dpt depth %dpt width 0pt\\right.$}" % (st, h, d))
    for lhs, rows in CASES:
        heads.append("C %s || %s" % (lhs, " || ".join("%s & %s" % rw for rw in rows)))
        body.append("\\setbox0\\hbox{$\\displaystyle %s \\begin{cases}%s\\end{cases}$}" % (
            lhs, " \\\\ ".join("%s & %s" % rw for rw in rows)))
    body = [body[0]] + ["\\typeout{FRAG %d}%s\\showbox0" % (i, b) for i, b in enumerate(body[1:])]
    wd = os.path.join(ROOT, "work", "run-files", "cases-fixture")
    os.makedirs(wd, exist_ok=True)
    with open(os.path.join(wd, "f.tex"), "w", encoding="utf-8") as f:
        f.write(PREAMBLE + "\n" + "\n".join(body) + "\n\\end{document}\n")
    env = dict(os.environ, max_print_line="100000", error_line="254", half_error_line="238")
    subprocess.run(["pdflatex", "-interaction=nonstopmode", "f.tex"], cwd=wd, env=env, capture_output=True)
    log = open(os.path.join(wd, "f.log"), encoding="latin-1").read()
    out = []
    for i, head in enumerate(heads):
        m = re.search(r"^FRAG %d\n(.*?)^! OK\." % i, log, re.S | re.M)
        if not m or "\n! " in m.group(1) or not m.group(1).startswith("> \\box0="):
            print("TeX error on", head); return 1
        out.append("%%%% %s\n%s" % (head, m.group(1).rstrip("\n")))
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print("%d cases -> %s" % (len(heads), OUT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
