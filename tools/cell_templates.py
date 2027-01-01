#!/usr/bin/env python3
"""cell_templates.py: writes inkdrill/cell_templates.json, the characters the scan judge's cell test knows
(inkdrill/cellshape.py): each as the scan route sets it, 10 pt Computer Modern at 600 dpi: its 12 x 12 bitmap
(classify.normalise), width and height in em, its number of holes, its class ("sign" or "letter") and the character a reading sets.
Needs pdflatex and mutool; run only to change the alphabet.

  python3 tools/cell_templates.py WORKDIR"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from inkdrill import pnmio, scanjudge as S  # noqa: E402

LATIN = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
GREEK = dict(alpha="α", beta="β", gamma="γ", delta="δ", epsilon="ϵ", varepsilon="ε", zeta="ζ", eta="η", theta="θ", iota="ι",
             kappa="κ", mu="µ", nu="ν", xi="ξ", pi="π", rho="ρ", sigma="σ", tau="τ", upsilon="υ", phi="ϕ", varphi="φ", chi="χ",
             psi="ψ", omega="ω", Gamma="Γ", Delta="∆", Theta="Θ", Lambda="Λ", Xi="Ξ", Pi="Π", Sigma="Σ", Upsilon="Υ", Phi="Φ",
             Psi="Ψ", Omega="Ω", partial="∂", nabla="∇", infty="∞", ell="ℓ", hbar="ħ", **{"lambda": "λ"})
SIGNS = {"-": "−", "+": "+", "=": "=", "<": "<", ">": ">", "\\leq": "≤", "\\geq": "≥", "\\pm": "±", "\\mp": "∓",
         "\\times": "×", "\\in": "∈", "\\neq": "≠", "\\equiv": "≡", "\\sim": "∼", "\\simeq": "≃", "\\approx": "≈",
         "\\rightarrow": "→", "\\leftarrow": "←", "\\subset": "⊂", "\\cup": "∪", "\\cap": "∩", "\\otimes": "⊗",
         "\\oplus": "⊕", "\\ll": "≪", "\\gg": "≫", "\\propto": "∝", "\\wedge": "∧"}


def main() -> int:
    wd = sys.argv[1]
    os.makedirs(wd, exist_ok=True)
    rows = [("letter", c, c) for c in LATIN] + [("letter", c, "\\mathrm{%s}" % c) for c in LATIN]
    rows += [("letter", c, c) for c in "0123456789"] + [("letter", u, "\\" + n) for n, u in GREEK.items()]
    rows += [("letter", c, "\\mathcal{%s}" % c) for c in "HLO"] + [("sign", u, t) for t, u in SIGNS.items()]
    with open(os.path.join(wd, "t.tex"), "w", encoding="utf-8") as fh:
        fh.write("\\documentclass[10pt]{article}\\usepackage[T1]{fontenc}\\usepackage{amsmath,amssymb}\\pagestyle{empty}"
                 "\\begin{document}" + "\\newpage ".join("\\noindent$%s$" % t for _, _, t in rows) + "\\end{document}\n")
    subprocess.run(["pdflatex", "-interaction=batchmode", "t.tex"], cwd=wd, stdout=subprocess.DEVNULL, check=True)
    pages = S.render(os.path.join(wd, "t.pdf"), os.path.join(wd, "p"), dpi=S.SNIP_DPI)
    assert len(pages) == len(rows)
    out, em = [], 10 / 72 * S.SNIP_DPI
    for (kind, char, _), p in zip(rows, pages):
        cs, m = S.components(p, S.SNIP_DPI), pnmio.load_mask(p, dpi=S.SNIP_DPI)
        b = (min(c[0] for c in cs), min(c[1] for c in cs), max(c[2] for c in cs), max(c[3] for c in cs))
        out.append([kind, char, "%036x" % S._normalise_box(m, *b), round((b[2] - b[0]) / em, 4), round((b[3] - b[1]) / em, 4), sum(c[4] for c in cs)])
        os.remove(p)
    with open(os.path.join(ROOT, "inkdrill", "cell_templates.json"), "w", encoding="utf-8") as fh:
        fh.write("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False) for r in out) + "\n]\n")
    print(len(out), "characters")
    return 0


if __name__ == "__main__":
    sys.exit(main())
