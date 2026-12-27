"""texmath_fixture.py -- record TeX's \\showbox of hand-written maths sources, the fixture tests/test_texmath.py reads.

Run once with pdflatex on PATH; it rewrites tests/fixtures/texmath-showbox.txt. The sources are written here, not
taken from any page: each construct of texmath in display and text style, and every symbol of latexmath's tables
once. The fixture holds TeX's printout verbatim, so the test's numbers are TeX's.

    python3 tools/texmath_fixture.py
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from inkdrill import latexmath as L  # noqa: E402

OUT = os.path.join(ROOT, "tests", "fixtures", "texmath-showbox.txt")
PREAMBLE = r"\RequirePackage{fix-cm}\documentclass{article}\usepackage[T1]{fontenc}\usepackage{amsmath}"

#: (display?, source): each line names the branch it is there for
CASES = [
    (False, "\\tilde{x}+\\bar{a}"),                        # accents on cmmi chars: skew from the skewchar kern
    (True, "\\hat{A}\\dot{y}\\vec{v}"),                    # an upright-height capital; \\vec from cmmi
    (False, "\\bar{a}_{i}^{2}+\\tilde{p}_{1}"),             # scripts move inside the accented char (§742)
    (False, "\\tilde{xy}\\hat{1}"),                         # an mlist nucleus: no skew; a digit (cmr, no skewchar)
    (True, "\\bar{\\mathrm{d}}\\tilde{l}\\check{i}"),          # accent family 0 under \\mathrm; a tall letter
    (False, "\\ddot{u}\\breve{e}\\acute{o}\\grave{a}"),      # the remaining accents once
    (False, "x^{\\tilde{n}}"),                            # an accent at script size
    (False, "\\tilde{x^{2}}"),                            # the nucleus is set cramped (its superscript lower)
    (False, "\\bar{.}"),                                  # a nucleus lower than the x-height: delta is its height
    (False, "d\\bar{f}"),                                 # no make_ord kern into an accent noad (cmmi kerns d f)
    (False, "x^{2}"),                                   # sup alone after a char (italic kern before it)
    (False, "a_{k}"),                                   # sub alone, sub1
    (False, "x_{i}^{2}"),                               # sub and sup, 4 theta clearance
    (False, "P_{x}^{2}"),                               # sub and sup on a char with italic correction (delta)
    (False, "V_{n}"),                                   # italic correction dropped under a subscript
    (False, "f'(x)+g''"),                               # LaTeX's prime, one and two
    (False, "y'^{2}"),                                  # a prime taking the following superscript
    (False, "^{2}x"),                                   # a script on an empty nucleus
    (False, "{x}^{2}+{ab}_{c}"),                        # a group: one ord is the nucleus; two make an mlist
    (False, "a+b=c-d"),                                 # bin and rel spacing
    (False, "-x+-y"),                                   # a bin at the start and after a bin becomes ord
    (False, "a+)"),                                     # a bin before close becomes ord
    (False, "(a, b; c)"),                               # punct spacing
    (False, "\\log_{2} x\\sin y"),                      # amsopn operators: kern 0, text chars, nolimits
    (False, "\\lim_{n} a_{n}\\max_{k} b"),              # displaylimits operators in text style
    (False, "\\sum_{i=1}^{n} x_{i}"),                   # big operator, text style: scripts beside it
    (False, "\\int_{0}^{1} f"),                         # nolimits: italic correction shifts the superscript
    (False, "\\frac{1}{2}"),                            # text fraction: script-style parts
    (False, "\\frac{a_{k}}{z^{k}}"),                    # text fraction with scriptscript scripts
    (False, "x\\,y\\:z\\;w\\!v"),                       # mu glue, negative included
    (False, "\\Omega_{k}^{\\prime}"),                   # an upright Greek capital (fam 0, code 10)
    (False, "ff1/2"),                                   # adjacent chars of one family without a kern
    (False, "df+dY"),                                   # make_ord kerns (cmmi10: d then f, d then Y)
    (False, "a+"),                                      # a final bin becomes ord
    (False, "\\mathrm{fx}+\\mathrm{d}x+\\mathrm{\\Gamma 2}"),  # fam 0 text chars: no italic kern mid-word
    (False, "\\{a\\}\\langle b\\rangle"),               # delimiters as plain chars
    (False, "x^{x^{x}}"),                               # scriptscript
    (True, "\\frac{a_{k}}{z^{k}}"),                     # display fraction, cramped sup in the denominator
    (True, "x=\\frac{1}{2}+y"),                         # a fraction as ord between rel and bin
    (True, "\\frac{1}{x+y}"),                           # the numerator narrower: reboxed with a kern-free glyph
    (True, "\\frac{a+b}{c}"),                           # the denominator narrower: a lone char reboxed with its kern
    (True, "\\frac{\\frac{a}{b}}{c}"),                  # a fraction in a fraction
    (True, "\\sum_{k=1}^{\\infty} \\frac{a_{k}}{z^{k}}"),  # display limits, larger operator (list tag)
    (True, "\\sum_{i} x"),                              # limits below only
    (True, "\\prod^{n} y"),                             # limits above only
    (True, "\\int_{0}^{\\infty} e^{-x}"),               # nolimits stays beside in display
    (True, "\\sum\\nolimits_{i} a\\int\\limits_{0}^{1} b"),  # explicit limits switches
    (True, "\\lim_{n\\to\\infty} x_{n}"),               # an operator word with limits
    (True, "x_{i}^{2}+\\frac{x^{2}}{y_{1}^{3}}"),       # display scripts (sup1)
]


#: text (\\hbox in T1 ecrm, 10 pt), for texline: each line names what it is there for
TEXT_CASES = [
    "office affluent flow baffle ruffle",               # f-ligatures, ffi and ffl
    "``quoted'' and `single' quotes",                   # quote ligatures, the boundary kern after ''
    "a--b and a---b, <<guillemets>> ,,low''",           # dash, guillemet and low-quote ligatures
    "''{}a ''\\S{} ''\\_x",                         # a word ends at a brace and before a robust command
    "AVAT To Ta Yo y. f? f!",                           # kerns, kerns before punctuation
    "Mr. X. said: yes; no, maybe) end. Why? Oh! USA. ok",  # space factors: 3000, 2000, 1500, 1250, 0, 999
    "Größe, Tübingen, Objektoberfläche, Maß",           # UTF-8 umlauts and sharp s in T1
    "don’t, ‘single’, “double”, „German“",              # typographic quotes from UTF-8
    "café, É, à, ç, ñ, Æ, ø",                           # composites and symbols from the tables
    "Ä. x and É. y",                                    # a non-ASCII capital's space factor
    "1–2 and A—B and 1679.",                            # UTF-8 dashes, digits before a period
    "a~b, a\\ b, x~ y, z\\   w",                      # tie and control space (blanks after it skipped)
    "R\\&D 50\\% \\#1 \\$5",                    # chardef commands stay in the word
    "\\{set\\} and {}grouped{} text",               # robust braces, empty groups
    "\"straight\" quotes",                            # the straight double quote, code 34
    "<!-- note -->",                                    # angle brackets and hyphens as text
    "the set \\(x_{i}\\) of \\(n\\) points.",   # inline maths in text
    "sum $a+b$. Next",                                  # the space factor after maths is 1000
    "Dr.~No and Mr.\\ X said",                        # a tie or control space after a period: no extra space
    "end. $x$ y and so. \\(z\\) w",                   # maths resets the space factor to 1000
    "end'' x and end''. y",                             # a boundary kern at a word end before a space and a period
]


def _symbols():
    """every table symbol once, in text style, between two ords so its class spacing shows"""
    names = sorted(L.GREEK) + sorted(L.UGREEK) + sorted(L.SY) + sorted(L.MI)
    out = ["a\\%s b" % n for n in names]
    out += ["a%sb" % c for c in sorted(L.CHARS) if c not in "{}"]
    return [(False, s) for s in out]


def main() -> int:
    cases = [("D" if d else "T", s) for d, s in CASES + _symbols()] + [("X", s) for s in TEXT_CASES]
    body = ["\\begin{document}\\showboxdepth=1000 \\showboxbreadth=100000 \\fontsize{10}{12}\\selectfont"]
    for i, (style, src) in enumerate(cases):
        inner = src if style == "X" else "$%s%s$" % ("\\displaystyle " if style == "D" else "", src)
        body.append("\\typeout{FRAG %d}\\setbox0\\hbox{%s}\\showbox0" % (i, inner))
    wd = os.path.join(ROOT, "work", "run-files", "texmath-fixture")
    os.makedirs(wd, exist_ok=True)
    with open(os.path.join(wd, "f.tex"), "w", encoding="utf-8") as f:
        f.write(PREAMBLE + "\n" + "\n".join(body) + "\n\\end{document}\n")
    env = dict(os.environ, max_print_line="100000", error_line="254", half_error_line="238")
    subprocess.run(["pdflatex", "-interaction=nonstopmode", "f.tex"], cwd=wd, env=env, capture_output=True)
    log = open(os.path.join(wd, "f.log"), encoding="latin-1").read()
    out = []
    for i, (style, src) in enumerate(cases):
        m = re.search(r"^FRAG %d\n(.*?)^! OK\." % i, log, re.S | re.M)
        if not m or "\n! " in m.group(1) or not m.group(1).startswith("> \\box0="):
            print("TeX error on", src); return 1
        out.append("%%%% %s %s\n%s" % (style, src, m.group(1).rstrip("\n")))
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print("%d cases -> %s" % (len(cases), OUT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
