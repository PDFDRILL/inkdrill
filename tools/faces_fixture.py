"""faces_fixture.py -- record TeX's \\showbox of text lines with \\textbf, \\textit, \\emph and of formulas with
\\mathbf, \\mathit: the fixture tests/test_texline.py's face cases read. The lines are written here, not taken from
any page.

    python3 tools/faces_fixture.py           # CM text (T1, EC) and CM maths: tests/fixtures/faces-cm.txt
    python3 tools/faces_fixture.py times     # \\usepackage{times}: tests/fixtures/faces-times.txt
    python3 tools/faces_fixture.py mathptmx  # \\usepackage{mathptmx}: tests/fixtures/faces-mathptmx.txt
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = r"\documentclass{article}\usepackage[T1]{fontenc}\usepackage{amsmath}"
PACKAGE = {"cm": "", "times": r"\usepackage{times}", "mathptmx": r"\usepackage{mathptmx}"}
#: a font's first use writes a line to the log between FRAG and the box: load every face before the first case
WARM = (r"\AtBeginDocument{\setbox0\hbox{\textbf{x}\textit{x}\textbf{\textit{x}}"
        r"$\mathbf{x}\mathit{x}\scriptstyle\mathbf{x}\mathit{x}\scriptscriptstyle\mathbf{x}\mathit{x}$}}")
CASES = [
    "a \\textbf{bold word} and plain text",
    "\\textit{italic} words, \\textit{shelf}, and \\textit{leaf}. Then \\textit{f} x",
    "\\emph{emphasis} in \\textit{a \\emph{nested} b} c",
    "\\textbf{\\textit{bold italic}} and \\textit{\\textbf{again}} here",
    "\\textbf{office affine fluffy} AV \\textbf{AVATAR To}",
    "\\textit{office affine} \\textit{V.} \\textit{f}) y",
    "Theorem. \\textit{Let x be given; then} it holds.",
    "\\textbf{Proof.} plain \\textbf{x} y",
    "x \\(\\mathbf{x} + \\mathit{diff} = \\mathbf{A}_{1}\\) y",
    "\\(\\mathbf{v}^{2} \\mathit{x}_{\\mathbf{n}} \\mathbf{0123} \\mathit{ab}\\)",
    "\\(\\mathbf{F}(\\mathbf{x}) = \\sum_{i} \\mathit{w}_{i}\\)",
]


def main() -> int:
    fam = sys.argv[1] if len(sys.argv) > 1 else "cm"
    out_path = os.path.join(ROOT, "tests", "fixtures", "faces-%s.txt" % fam)
    body = ["\\begin{document}\\showboxdepth=1000 \\showboxbreadth=100000 \\fontsize{10}{12}\\selectfont"]
    for i, src in enumerate(CASES):
        body.append("\\typeout{FRAG %d}\\setbox0\\hbox{%s}\\showbox0" % (i, src))
    wd = os.path.join(ROOT, "work", "run-files", "faces-fixture-" + fam)
    os.makedirs(wd, exist_ok=True)
    with open(os.path.join(wd, "f.tex"), "w", encoding="utf-8") as f:
        f.write(BASE + PACKAGE[fam] + WARM + "\n" + "\n".join(body) + "\n\\end{document}\n")
    env = dict(os.environ, max_print_line="100000", error_line="254", half_error_line="238")
    subprocess.run(["pdflatex", "-interaction=nonstopmode", "f.tex"], cwd=wd, env=env, capture_output=True)
    log = open(os.path.join(wd, "f.log"), encoding="latin-1").read()
    out = []
    for i, src in enumerate(CASES):
        m = re.search(r"^FRAG %d\n(.*?)^! OK\." % i, log, re.S | re.M)
        if not m or "\n! " in m.group(1) or not m.group(1).startswith("> \\box0="):
            print("TeX error on", src); return 1
        out.append("%%%% X %s\n%s" % (src, m.group(1).rstrip("\n")))
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print("%d cases -> %s" % (len(CASES), out_path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
