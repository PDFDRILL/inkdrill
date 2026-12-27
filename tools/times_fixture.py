"""times_fixture.py -- record TeX's \\showbox of hand-written text lines in Times (\\usepackage{times}: T1 ptmr8t), the
fixture tests/test_texline.py's Times cases read.

Run once with pdflatex on PATH; it rewrites tests/fixtures/times-showbox.txt. The sources are texmath_fixture's text
cases plus lines for Times' own ligatures and kerns, written here, not taken from any page.

    python3 tools/times_fixture.py
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from texmath_fixture import TEXT_CASES  # noqa: E402

OUT = os.path.join(ROOT, "tests", "fixtures", "times-showbox.txt")
PREAMBLE = r"\documentclass{article}\usepackage[T1]{fontenc}\usepackage{amsmath}\usepackage{times}"
#: Times' ligatures (ff fi fl ffi ffl: virtual, f + kern + f), its kern pairs, the upper half, sentence space
TIMES_CASES = ["office affine fluffy baffle shuffle", "AVATAR To Wa Yo P. LT", "Größe Straße Äpfel über",
               "Then it ends. And again: yes; no", "x \\(f_{1} \\ge 2\\) ff"]


def main() -> int:
    cases = list(TEXT_CASES) + TIMES_CASES
    body = ["\\begin{document}\\showboxdepth=1000 \\showboxbreadth=100000 \\fontsize{10}{12}\\selectfont"]
    for i, src in enumerate(cases):
        body.append("\\typeout{FRAG %d}\\setbox0\\hbox{%s}\\showbox0" % (i, src))
    wd = os.path.join(ROOT, "work", "run-files", "times-fixture")
    os.makedirs(wd, exist_ok=True)
    with open(os.path.join(wd, "f.tex"), "w", encoding="utf-8") as f:
        f.write(PREAMBLE + "\n" + "\n".join(body) + "\n\\end{document}\n")
    env = dict(os.environ, max_print_line="100000", error_line="254", half_error_line="238")
    subprocess.run(["pdflatex", "-interaction=nonstopmode", "f.tex"], cwd=wd, env=env, capture_output=True)
    log = open(os.path.join(wd, "f.log"), encoding="latin-1").read()
    out = []
    for i, src in enumerate(cases):
        m = re.search(r"^FRAG %d\n(.*?)^! OK\." % i, log, re.S | re.M)
        if not m or "\n! " in m.group(1) or not m.group(1).startswith("> \\box0="):
            print("TeX error on", src); return 1
        out.append("%%%% X %s\n%s" % (src, m.group(1).rstrip("\n")))
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print("%d cases -> %s" % (len(cases), OUT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
