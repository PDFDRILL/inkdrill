"""The judge's glyph window on two real pages, read from the library in place (nothing is copied into the repository:
one page is a commercial book set in Minion Pro, whose program the page embeds).

Gated on `INKDRILL_CORPUS`, like the other corpus modules:

    INKDRILL_CORPUS=~/pdfdrill-library python3 -m unittest tests.test_judge_corpus

And OT1_SF_MATH on arxiv.2002.06055 p165 (a script \\mathsf at ot1cmss.fd's own size).

And MATH_SIZES_T1: twelve eqlists T1 records (human-checked, ink-exact on bc35274) that 6cf21a3's math_sizes flagged, all
on script glyphs: a limit's letters (\\sum_{cls'}, holim_{i \\in I}) are not raised, so counting raised letters only lost
their vote or let a running header veto it; a text face's raised letters (Helvetica's \\inf, Times maths italics at two
sizes) voted with the digits. Each must read exact. Two more that 6ec923f flagged (exact on e9f5240): a smaller
block's scripts voted for the body (arxiv.1404.2443 p1), and a 9 pt block's CMMI9 at 8.966 bp escaped its Times
text's veto at 9.0 (arxiv.2110.03469 p21).
And two that 88d0722's page geometry flagged on rules only (exact on 5adaad0, every glyph paired): the same setting
stood a part of a pixel elsewhere on the raster, and one side's rule was no rule on the other: an \\underbrace's arm of 6
rows against 7 (arxiv.2605.30882v1 p8), a \\frac bar at page_rules' 1.5 glyph heights (arxiv.2310.10631v3 p4).

OWN_WINDOW widens a pair's window to the reading glyph's quad where the two characters differ, and only there:
- arxiv.2309.13736 p15: the author's \\mathcal{M}_{m\\times r} where the page prints n (CMMI8). In the page glyph's
  quad alone the m's first two arches lay over the n and its third went uncounted: xor 44, solid 1, residual 0
  (eqlists fp-letter). It must be a glyph finding.
- lib:1ad7028d4990 p312: the reading is set in the page's own MinionPro-Cn. The setter took Minion's f_h, traced
  under f, for every f; now it sets f_t, f_b, f_h where the page did, and no f is flagged (setter.lig_of). With the
  setter as it was, the window of one character must stay the page glyph's quad: widened, the ligature's h counted
  against the page's f alone (xor 11 -> 296, b063d9f).
"""
from __future__ import annotations

import io
import os
import tempfile
import unittest
from unittest import mock

from inkdrill import judge, private, rects, setter

_ROOT = os.environ.get("INKDRILL_CORPUS")


def _doc(doc_id: str) -> str | None:
    """the library folder whose id is doc_id, found by name (private folders are dropped unopened); eqlists' rows give a
    short arXiv folder as its bare name, which private.doc_id no longer returns"""
    for n in private.library_names(_ROOT):
        if doc_id in (n, private.doc_id(n)):
            return os.path.join(_ROOT, n)
    return None


# (tool, doc, page, obj_id, x0, y0, x1, y1, latex, pdf, packages, ...): the rows as eqlists' cand.tsv gives them, the pdf
# found in the library
MATH_SIZES_T1 = [
    ('author', 'arxiv.1801.06136', '4', 'mathpix|arxiv.1801.06136|4|df38badec875460f89550d40a63c8ead|6', '113.18', '551.81', '287.14', '577.73', '[{\\ensuremath{\\bm{{C}}}} ^j, {\\ensuremath{\\bm{{\\phi}}}} _j] \\gets \\operatorname*{arg\\, min} _{{\\ensuremath{\\bm{{c}}}}  \\in \\ensuremath{\\mathbb{R}} _+^{k \\times 1} ,\\, s \\in [-M, M]} \\|{\\ensuremath{\\bm{{A}}}} ^j - {\\ensuremath{\\bm{{B}}}}  \\boxtimes _{{\\ensuremath{\\bm{{\\theta}}}} , s} {\\ensuremath{\\bm{{c}}}} \\|_F', None, 'graphicx,xspace,mathtools,bm', '', '', '[twoside,leqno,twocolumn]{article}'),
    ('author', 'arxiv.1801.06136', '5', 'mathpix|arxiv.1801.06136|5|d75ac58633b84afd8bb0cc2eb4917069|7', '74.88', '400.03', '282.82', '424.80', '\\operatorname*{arg\\, min} _{{\\ensuremath{\\bm{{c}}}}  \\in \\ensuremath{\\mathbb{R}} _+^{k \\times 1} } \\|{\\ensuremath{\\bm{{a}}}}  - (\\sigma({\\ensuremath{\\bm{{\\theta}}}} +t) {\\ensuremath{\\bm{{B}}}}  \\boxtimes  {\\ensuremath{\\bm{{C}}}}  + (1-\\sigma({\\ensuremath{\\bm{{\\theta}}}} +t)) {\\ensuremath{\\bm{{B}}}}  {\\ensuremath{\\bm{{c}}}} )\\|_F \\;.', None, 'graphicx,xspace,mathtools,bm', '', '', '[twoside,leqno,twocolumn]{article}'),
    ('author', 'arxiv.1801.06136', '5', 'mathpix|arxiv.1801.06136|5|b026fcbf06e84bb280c039c8e6d1bc50|9', '62.50', '572.83', '281.38', '605.95', '\\begin{aligned}\\operatorname*{arg\\, min} _{{\\ensuremath{\\bm{{c}}}}  \\in \\ensuremath{\\mathbb{R}} _+^{k \\times 1} } \\|{\\ensuremath{\\bm{{a}}}}  - {\\ensuremath{\\bm{{Y}}}} ({\\ensuremath{\\bm{{c}}}} ) {\\ensuremath{\\bm{{c}}}} \\|_F , \\;   {\\ensuremath{\\bm{{Y}}}} ({\\ensuremath{\\bm{{c}}}} )_{ij} = \\begin{cases}            1 & j = \\varphi(i, {\\ensuremath{\\bm{{c}}}} )   \\\\            1-{\\ensuremath{\\bm{{\\alpha}}}} _i &  \\text{otherwise \\;.}          \\end{cases}\\end{aligned}', None, 'graphicx,xspace,mathtools,bm', '', '', '[twoside,leqno,twocolumn]{article}'),
    ('author', 'arxiv.2210.07763', '5', 'mathpix|arxiv.2210.07763|5|d36d7e24c8b04028960a89946cc7bd52|1', '89.86', '603.36', '257.47', '627.55', "IDF(cls) = \\frac{\\sum_{cls' \\in CLS}size(cls')}{\\sum_{cls' \\in CLS}size(cls') \\times \\sigma(cls,cls')}", None, '', '', '', '[sigconf]{acmart}'),
    ('author', 'arxiv.1906.02691', '33', 'mathpix|arxiv.1906.02691|33|262eb6b62d6e4c559893176e460e372d|51', '67.08', '97.88', '346.33', '152.58', '\\begin{aligned}&D_{KL}(q_{\\mathcal{D},\\boldsymbol{\\phi} } ({\\mathbf{x}} ,{\\mathbf{z}} ) || p_{\\boldsymbol{\\theta} } ({\\mathbf{x}} ,{\\mathbf{z}} ))\\\\ &= D_{KL}(q_\\mathcal{D} ({\\mathbf{x}} ) || p_{\\boldsymbol{\\theta} } ({\\mathbf{x}} )) + {\\mathbb{E}_{q_\\mathcal{D} ({\\mathbf{x}} )}\\left[D_{KL}(q_{\\mathcal{D},\\boldsymbol{\\phi} } ({\\mathbf{z}} |{\\mathbf{x}} ) || p_{\\boldsymbol{\\theta} } ({\\mathbf{z}} |{\\mathbf{x}} ))\\right]}\\\\ &\\geq D_{KL}(q_\\mathcal{D} ({\\mathbf{x}} ) || p_{\\boldsymbol{\\theta} } ({\\mathbf{x}} ))\\end{aligned}', None, 'mathtools', '', '', '[MAL,biber]{nowfnt}'),
    ('author', 'arxiv.1101.4542', '13', 'mathpix|arxiv.1101.4542|13|70918bd806cb44c597e0cc34663c98c9|20', '150.91', '352.80', '449.86', '366.34', '\\{{\\mathbf{1}} := {\\mathbf{1}}_0, {\\mathbf{e}}_0, {\\mathbf{e}}_1, {\\mathbf{e}}_2,{\\mathbf{E}}_0 := {\\mathbf{{{\\mathbf{e}}_{1}}{{\\mathbf{e}}_{2}}}}, {\\mathbf{E}}_1 := {\\mathbf{{{\\mathbf{e}}_{2}}{{\\mathbf{e}}_{0}}}}, {\\mathbf{E}}_2 := {\\mathbf{{{\\mathbf{e}}_{0}}{{\\mathbf{e}}_{1}}}}, {\\mathbf{I}} := {\\mathbf{e}}_0 {\\mathbf{e}}_1 {\\mathbf{e}}_2\\}', None, 'graphicx,xspace,xcolor'),
    ('author', 'arxiv.1901.05873', '6', 'mathpix|arxiv.1901.05873|6|62568fbd593a446aa8d9d9d71cb86681|1', '79.49', '254.02', '271.58', '265.82', 'a_{0}x + b_{0}y + c_{0} = 0,~~~~~~~ a_{1}x + b_{1}y + c_{1} = 0', None, 'xspace,graphicx,xcolor', '', '', '[oneside,twocolumn]{article}'),
    ('author', 'arxiv.1901.05873', '6', 'mathpix|arxiv.1901.05873|6|e9b310f0bc4a46dfac4db0575424cb5a|2', '349.34', '633.31', '522.72', '645.12', '{{\\mathbf{E}}_{0}} := {{\\mathbf{e}}_{1}}{{\\mathbf{e}}_{2}},~~~ {{\\mathbf{E}}_{1}}:={{\\mathbf{e}}_{2}}{{\\mathbf{e}}_{0}}, ~~~{{\\mathbf{E}}_{2}}:={{\\mathbf{e}}_{0}}{{\\mathbf{e}}_{1}}', None, 'xspace,graphicx,xcolor', '', '', '[oneside,twocolumn]{article}'),
    ('author', 'arxiv.2103.01507', '76', 'mathpix|arxiv.2103.01507|76|9495504e32d544dd87f96f468751eb53|368', '269.28', '506.02', '342.43', '520.99', '\\lambda \\mapsto \\Sigma^{\\deg} {\\mathbb k} [\\Pi_{> \\lambda}]', None, 'graphicx,xy,mathtools,tikz-cd', '', '', 'amsart'),
    ('author', 'arxiv.2103.01507', '76', 'mathpix|arxiv.2103.01507|76|8f7b9cb44f264fa9add6fedb0a584eb5|369', '266.11', '543.74', '345.31', '561.02', '\\lambda \\mapsto \\operatorname*{holim} _{i \\in I} |\\delta_{i, >\\lambda}|.', None, 'graphicx,xy,mathtools,tikz-cd', '', '', 'amsart'),
    ('author', 'arxiv.2002.05993', '6', 'mathpix|arxiv.2002.05993|6|bf6f7ab5e2534feb951236fe87086f1a|18', '233.86', '687.46', '378.72', '701.57', '\\mathbf{A} ^{*_P}=(\\mathbf{A}  \\wedge \\mathbf{e} _\\infty)^{*\\sharp}=(\\mathbf{A} ^\\sharp \\wedge \\mathbf{e} _0)^*.', None, 'mathtools,xy,xcolor', '', '', 'amsart'),
    ('author', '2002.05993_OCR', '6', 'mathpix|2002.05993_OCR|6|b61228207717431e944a14a47e6903d2|18', '233.86', '687.46', '378.72', '701.57', '\\mathbf{A} ^{*_P}=(\\mathbf{A}  \\wedge \\mathbf{e} _\\infty)^{*\\sharp}=(\\mathbf{A} ^\\sharp \\wedge \\mathbf{e} _0)^*.', None, 'mathtools,xy,xcolor', '', '', 'amsart'),
    ('author', 'arxiv.1404.2443', '1', 'mathpix|arxiv.1404.2443|1|3554049e67604992a05955baa2364604|0', '215.71', '627.39', '379.00', '641.78', '\\operatorname{ic} (P)=\\operatorname{xc} ({{P}^\\circ})=\\operatorname{xc} (P)=\\operatorname{ic} ({{P}^\\circ}).', None, 'graphicx', '', '', '[11pt]{article}'),
    ('author', 'arxiv.2110.03469', '21', 'mathpix|arxiv.2110.03469|21|62555581ad134d58a3facec9f6d820d5|15', '262.94', '228.38', '348.19', '252.00', 'n _0(\\epsilon,\\delta) = \\frac{1}{\\epsilon}\\log\\frac{1}{\\delta}\\enspace .', None, 'graphicx,xspace', '', '', 'article'),
    ('author', 'arxiv.2605.30882v1', '8', 'mathpix|arxiv.2605.30882v1|8|5d75bcff6fcb45b08e35d4c565687972|2000017', '111.46', '149.76', '483.84', '206.78', '\\begin{align*}     \\mathcal{F}_l &= A^*_{q_l}(\\mu_{q_l}) + A_{p_l}(\\eta_{p_l}) - \\eta_{p_l}^\\top \\mu_{q_l} - \\mathbb{E}_{q_l} [\\xi_{\\phi_l}(\\check{x}_l)^\\top \\check{x}_{l-1}] + \\mathbb{E}_{q_l} [A_{\\phi_l}(\\xi_{\\phi_l}(\\check{x}_l))] - \\log h_{x_{l-1}} \\\\     &= \\underbrace{A_{q_l}^*(\\mu_{q_l})+A_{p_l}(\\eta_{p_l})-\\eta_{p_l}^\\top\\mu_{q_l}}_{\\text{KLD terms}}\\underbrace{-\\bar\\xi_{\\phi_l}^\\top\\check x_{l-1}+\\frac{1}{2}\\bar\\xi_{\\phi_l}^\\top G_{\\phi_l}\\bar\\xi_{\\phi_l}+\\frac{1}{2}\\text{Tr}[G_{\\phi_l}\\Sigma_{\\xi_{\\phi_l}}]-\\log h_{x_{l-1}}}_{\\text{Log-likelihood terms}}. \\end{align*}', None, 'graphicx,xcolor', '', '', 'article'),
    ('author', 'arxiv.2310.10631v3', '4', 'mathpix|arxiv.2310.10631v3|4|e9353e5c49a3416fbbd3e122c3a7088f|2000000', '167.04', '417.02', '442.94', '556.99', '\\begin{align*} \\sum_{k=2}^{\\infty} f(k) &= \\sum_{k=2}^{\\infty} \\sum_{j=2}^{2008} \\frac{1}{j^k} = \\sum_{j=2}^{2008} \\sum_{k=2}^{\\infty} \\frac{1}{j^k}= \\sum_{j=2}^{2008} \\frac{1}{j^2} \\sum_{k=0}^{\\infty} \\frac{1}{j^k}= \\sum_{j=2}^{2008} \\frac{1}{j^2} \\frac{1}{1-\\frac{1}{j}}\\\\ &= \\sum_{j=2}^{2008} \\frac{1}{j(j-1)}= \\sum_{j=2}^{2008} \\left(\\frac{1}{j-1} - \\frac{1}{j}\\right)\\\\  &= \\left(\\frac{1}{1} - \\frac{1}{2}\\right) + \\left(\\frac{1}{2} - \\frac{1}{3}\\right) + \\dots + \\left(\\frac{1}{2007} - \\frac{1}{2008}\\right)\\\\ &= 1 - \\frac{1}{2008}\\\\ &= \\boxed{\\frac{2007}{2008}}. \\end{align*}', None, 'xcolor,xspace,graphicx,bm', '', '', 'article'),
]


@unittest.skipUnless(_ROOT and os.path.isdir(_ROOT), "INKDRILL_CORPUS names no library")
class JudgeWindowCorpus(unittest.TestCase):

    def test_a_wider_reading_letter_is_a_glyph_finding(self):
        d = _doc("arxiv.2309.13736")
        if d is None:
            self.skipTest("arxiv.2309.13736 is not in the library")
        latex = ("\\mu^{-1}(M) \\,=\\, \\left\\{  \\left( AT^{-1},TB \\right) \\, | \\, T\\in\\operatorname{GL} _r("
                 "\\mathbb{K} ) \\right\\} \\, \\subset \\,  \\mathcal{M} _{m\\times r}\\times \\mathcal{M} _{r\\times n}"
                 "\\, .")
        row = ["author", "arxiv.2309.13736", "15", "fp-letter", "149.18", "609.41", "461.95", "627.55", latex,
               os.path.join(d, "arxiv.2309.13736.pdf"),
               "xy,bbm,mathrsfs,mathtools,breqn,bm,siunitx,xcolor,tikz-cd", "", "", "[12pt]{extarticle}"]
        got = {}
        with tempfile.TemporaryDirectory(prefix="test-judge-corpus-nm-", dir=os.environ.get("TMPDIR")) as w:
            tsv = os.path.join(w, "r.tsv")
            with open(tsv, "w", encoding="utf-8") as fh:
                fh.write("\t".join(row) + "\n")
            for wide in (True, False):
                with mock.patch.object(judge, "OWN_WINDOW", wide):
                    r, = rects.judge_rects(tsv, os.path.join(w, "w%d" % wide))
                with open(r["judge_out"], encoding="utf-8") as fh:
                    got[wide] = (r, [ln.split() for ln in fh if ln.startswith("G ") and ln.split()[2:4] == ["n", "m"]])
        r, nm = got[True]
        self.assertEqual(r["status"], "OK", r)
        self.assertEqual([(g[8], g[-1]) for g in nm], [("1", "g")], nm)
        self.assertGreater(float(r["residual"]), 0.0, r)
        r, nm = got[False]                              # the defect, as eqlists found it
        self.assertEqual([g[-1] for g in nm], ["-"], nm)
        self.assertEqual(r["residual"], "0.0000", r)

    def test_a_script_mathsf_at_the_fds_own_size(self):
        """OT1_SF_MATH: arxiv.2002.06055 p165 (amsbook, no fix-cm) sets its tikz-cd label \\mathsf{\\Delta} in cmss8 at
        8 pt, ot1cmss.fd's listed size; the judge's fix-cm scaled it to 7.5 pt and the Delta flagged (xor 108, solid
        24). The author's own LaTeX reads exact with the fd's sizes"""
        d = _doc("arxiv.2002.06055")
        if d is None:
            self.skipTest("arxiv.2002.06055 is not in the library")
        latex = ("\\begin{aligned}\\begin{tikzcd} \\mathsf{B}  \\ar{r}{\\mathsf{\\Delta} } & \\mathsf{Bicat} "
                 "^{\\mathsf{ps}} (\\mathsf{A} ,\\mathsf{B} ) \\end{tikzcd}\\end{aligned}")
        row = ["author", "arxiv.2002.06055", "165", "cmss8", "256.90", "168.19", "354.53", "184.32", latex,
               os.path.join(d, "arxiv.2002.06055.pdf"), "bbm,graphicx,xcolor,mathtools,tikz-cd", "", "", "amsbook"]
        got = {}
        with tempfile.TemporaryDirectory(prefix="test-judge-corpus-sf-", dir=os.environ.get("TMPDIR")) as w:
            tsv = os.path.join(w, "r.tsv")
            with open(tsv, "w", encoding="utf-8") as fh:
                fh.write("\t".join(row) + "\n")
            for fixed in (True, False):
                with mock.patch.object(judge, "OT1_SF_MATH", judge.OT1_SF_MATH if fixed else ""):
                    r, = rects.judge_rects(tsv, os.path.join(w, "w%d" % fixed))
                with open(r["judge_out"], encoding="utf-8") as fh:
                    got[fixed] = (r, [ln.split() for ln in fh if ln.startswith("G ") and "CMSS8" in ln])
        r, gs = got[True]
        self.assertEqual((r["status"], r["residual"]), ("OK", "0.0000"), (r, gs))
        self.assertTrue(gs and all(g[8] == "0" for g in gs), gs)
        r, gs = got[False]                              # fix-cm's 7.5 pt cmss8
        self.assertEqual(r["status"], "OK", r)
        self.assertTrue(any(g[8] == "1" for g in gs), gs)

    def test_math_sizes_t1_records_read_exact(self):
        """MATH_SIZES_T1: the 16 records, judged as eqlists judges them; each residual 0"""
        rows = []
        for r in MATH_SIZES_T1:
            d = _doc(r[1])
            if d is None:
                self.skipTest("%s is not in the library" % r[1])
            r = list(r)
            r[9] = os.path.join(d, r[1] + ".pdf")
            rows.append(r)
        with tempfile.TemporaryDirectory(prefix="test-judge-corpus-t1-", dir=os.environ.get("TMPDIR")) as w:
            tsv = os.path.join(w, "r.tsv")
            with open(tsv, "w", encoding="utf-8") as fh:
                fh.writelines("\t".join(r) + "\n" for r in rows)
            got = [(r.get("obj_id"), r["status"], r["residual"], r["glyph"]) for r in rects.judge_rects(tsv, os.path.join(w, "j"))]
        self.assertEqual(len(got), len(rows), got)
        self.assertEqual([g for g in got if g[1:] != ("OK", "0.0000", 0)], [], got)

    def test_the_pages_own_ligatures_are_set_and_a_ligature_drawn_for_a_letter_keeps_its_window(self):
        d = _doc("lib:1ad7028d4990")
        if d is None:
            self.skipTest("lib:1ad7028d4990 is not in the library")
        stem = os.path.join(d, os.path.basename(d))

        lig_of = setter.lig_of

        def old_lig_of(name):                       # before: only the five ligatures TeX makes
            j = lig_of(name)
            return j if j in setter.LIGS else None
        got = {}
        with tempfile.TemporaryDirectory(prefix="test-judge-corpus-lig-", dir=os.environ.get("TMPDIR")) as w:
            for old, wide, one in ((False, True, False), (True, False, False), (True, True, False), (True, True, True)):
                buf = io.StringIO()
                with mock.patch.object(judge, "OWN_WINDOW", wide), mock.patch.object(judge, "OWN_WINDOW_ONE", one), \
                        mock.patch.object(setter, "lig_of", old_lig_of if old else lig_of):
                    judge.judge(stem + ".pdf", 312, stem + ".lines.json", os.path.join(w, "w%d%d%d" % (old, wide, one)),
                                out=buf, route="glyph")
                got[old, wide, one] = [(g[1], g[8], g[-1]) for g in (ln.split() for ln in buf.getvalue().splitlines())
                                       if g[:1] == ["G"] and g[2:4] == ["f", "f"] and "MinionPro-Cn" in g[11]]
        flags = lambda v: sum(f == "1" for _, f, _ in v)
        now = got[False, True, False]
        self.assertGreater(len(now), 40, "the page's f's of MinionPro-Cn paired")
        self.assertEqual(flags(now), 0, now)                 # f, f_t, f_b, f_h: each as the page set it
        # the setter as it was: Minion's f_h, traced under f, set every f of the reading. The window of one character
        # is the page glyph's quad (b063d9f widened it: 8 -> 32 f's flagged)
        old = got[True, False, False]
        self.assertGreater(flags(old), 0, old)
        self.assertEqual(got[True, True, False], old)
        self.assertGreater(flags(got[True, True, True]), flags(old))

if __name__ == "__main__":
    unittest.main()
