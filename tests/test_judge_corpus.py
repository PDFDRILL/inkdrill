"""The judge's glyph window on two real pages, read from the library in place (nothing is copied into the repository:
one page is a commercial book set in Minion Pro, whose program the page embeds).

Gated on `INKDRILL_CORPUS`, like the other corpus modules:

    INKDRILL_CORPUS=~/pdfdrill-library python3 -m unittest tests.test_judge_corpus

And OT1_SF_MATH on arxiv.2002.06055 p165 (a script \\mathsf at ot1cmss.fd's own size).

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
    """the library folder whose id is doc_id, found by name (private folders are dropped unopened)"""
    for n in private.library_names(_ROOT):
        if private.doc_id(n) == doc_id:
            return os.path.join(_ROOT, n)
    return None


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
