"""T-0179 review queue: the rows of a PatentME output whose two readings (MathML reference, pix2text) differ in at
least one SYMBOL token, with the differing tokens, and the judged verdict where a row was judged by eye.

    python3 tools/t0179_review_queue.py OUT_DIR JUDGED.tsv > results/t0179-review-queue.tsv

OUT_DIR holds batch-NNNN folders (rows.tsv, mathml.tex, p2t.tex: pdfdrill's patentme tables). Only rows where both
readings are ok are read. Tokens: spacing, style wrappers, braces, sizing and environment words are dropped and
spellings of one symbol mapped together (\\cfrac/\\frac, \\le/\\leq, ...), so a row differs in what it says,
not in how it is spelled. Differing ops come from difflib over the two token sequences.

Why a queue and not a flag (2026-11-30): of 50 rows drawn (seed 20261130) from the 471 of the 1,000 T-0176 test rows
that differ, 5 have a wrong reference (results/t0179-judged50.tsv, verdict ref or both). Four ink-based scores
(local mismatch, token-pixel hit share, template search, a counterfactual patched reference) did not separate them
from the 45 others: one glyph moves a formula's residual by about as much as layout noise. The flag is parked; this
list is what a reviewer reads instead. Nothing in the reference is changed.
"""
import csv
import difflib
import os
import re
import sys

DROP = set(r"""\displaystyle \textstyle \scriptstyle \mathrm \mathit \mathbf \mathsf \mathtt \textrm \text \textit \textbf
\operatorname \mathcal \mathbb \boldsymbol \bm \left \right \big \Big \bigg \Bigg \bigl \bigr \Bigl \Bigr \quad \qquad
\, \; \: \! \  \~ ~ \hfill \hspace \vspace \phantom \limits \nolimits \begin \end \\ & \kern \mathop \mathbin \mathrel
\mathord \mathopen \mathclose \strut \displaylimits \hline \rm \it \bf \cal \mathstrut \patblank""".split()) | {"\\ "}
ENV = {"array","matrix","pmatrix","bmatrix","vmatrix","cases","aligned","gathered","split","c","l","r","cc","ll","rr",
       "lll","ccc","cl","lc","rl","lr","cccc","llll"}
SAME = {r"\cfrac": r"\frac", r"\dfrac": r"\frac", r"\tfrac": r"\frac", r"\ast": "*", r"\cdot": r"\cdot",
        r"\le": r"\leq", r"\ge": r"\geq", r"\leqslant": r"\leq", r"\geqslant": r"\geq", r"\neq": r"\ne",
        r"\to": r"\rightarrow", r"\lbrace": "{", r"\rbrace": "}", r"\{": "{", r"\}": "}", r"\lbrack": "[",
        r"\rbrack": "]", r"\vert": "|", r"\mid": "|", r"\lvert": "|", r"\rvert": "|", r"\prime": "'",
        r"\epsilon": r"\varepsilon", r"\phi": r"\varphi", r"\overrightarrow": r"\vec", r"\rightharpoonup": r"\vec",
        r"\stackrel": "", r"\overset": "", r"\lfloor": r"\lfloor", "−": "-", "×": r"\times", r"\%": "%", r"\_": "_t",
        r"\mathrm{d}": "d", r"\dots": r"\ldots", r"\cdots": r"\ldots", r"\dotsc": r"\ldots", r"\dotsb": r"\ldots"}
def tokens(s):
    s = re.sub(r"\\(begin|end)\{[a-z*]+\}(\{[lcr|]*\})?", " ", s)
    s = s.replace("$", " ")
    out = []
    for t in re.findall(r"\\[A-Za-z]+|\\.|[^\s{}]", s):
        if t in DROP: continue
        t = SAME.get(t, t)
        if t == "" or t in ("^", "_"): continue
        out.append(t)
    return out


def diff_ops(a, p):
    return ["%s|%s" % (" ".join(a[i1:i2]) or "-", " ".join(p[j1:j2]) or "-")
            for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, p, autojunk=False).get_opcodes() if op != "equal"]


def main(argv):
    out_dir, judged = argv[1], argv[2]
    verdict = {(r["batch"], r["page"]): (r["verdict"], r["why"])
               for r in csv.DictReader(open(judged, encoding="utf-8"), delimiter="\t")}
    w = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    w.writerow(["batch", "page", "img_name", "differing_tokens", "judged", "reference_error", "why"])
    n = both = 0
    for b in sorted(d for d in os.listdir(out_dir) if d.startswith("batch-")):
        tex = {}
        for s in ("mathml", "p2t"):
            t = open(os.path.join(out_dir, b, s + ".tex"), encoding="utf-8").read()
            tex[s] = re.findall(r"\\begin\{patrow\}(.*?)\\end\{patrow\}", t, re.S)
        for r in csv.DictReader(open(os.path.join(out_dir, b, "rows.tsv"), encoding="utf-8"), delimiter="\t"):
            if r["mathml_status"] != "ok" or r["p2t_status"] != "ok":
                continue
            both += 1
            k = int(r["page"]) - 1
            a, p = tokens(tex["mathml"][k]), tokens(tex["p2t"][k])
            if a == p:
                continue
            n += 1
            v, why = verdict.get((b, r["page"]), ("", ""))
            w.writerow([b, r["page"], r["img_name"], "  ".join(diff_ops(a, p)), v,
                        "yes" if v in ("ref", "both") else ("no" if v else ""), why])
    print("t0179_review_queue: %d rows with both readings ok, %d differ in symbol tokens" % (both, n), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
