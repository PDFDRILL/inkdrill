"""The judge's glyph window on two real pages, read from the library in place (nothing is copied into the repository:
one page is a commercial book set in Minion Pro, whose program the page embeds).

Gated on `INKDRILL_CORPUS`, like the other corpus modules:

    INKDRILL_CORPUS=~/pdfdrill-library python3 -m unittest tests.test_judge_corpus

OWN_WINDOW widens a pair's window to the reading glyph's quad where the two characters differ, and only there:
- arxiv.2309.13736 p15: the author's \\mathcal{M}_{m\\times r} where the page prints n (CMMI8). In the page glyph's
  quad alone the m's first two arches lay over the n and its third went uncounted: xor 44, solid 1, residual 0
  (eqlists fp-letter). It must be a glyph finding.
- lib:1ad7028d4990 p312: the reading is set in the page's own MinionPro-Cn, which draws the ligature f_h for a letter
  f. Widened for one character, the ligature's h was counted against the page's f alone (xor 11 -> 296, b063d9f).
  Its f's must be judged as with the page glyph's quad alone.
"""
from __future__ import annotations

import io
import os
import tempfile
import unittest
from unittest import mock

from inkdrill import judge, private, rects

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

    def test_a_ligature_drawn_for_one_letter_is_not_counted_against_it(self):
        d = _doc("lib:1ad7028d4990")
        if d is None:
            self.skipTest("lib:1ad7028d4990 is not in the library")
        stem = os.path.join(d, os.path.basename(d))
        got = {}
        with tempfile.TemporaryDirectory(prefix="test-judge-corpus-lig-", dir=os.environ.get("TMPDIR")) as w:
            for wide, one in ((False, False), (True, False), (True, True)):
                buf = io.StringIO()
                with mock.patch.object(judge, "OWN_WINDOW", wide), mock.patch.object(judge, "OWN_WINDOW_ONE", one):
                    judge.judge(stem + ".pdf", 312, stem + ".lines.json", os.path.join(w, "w%d%d" % (wide, one)),
                                out=buf, route="glyph")
                got[wide, one] = [(g[1], g[8], g[-1]) for g in (ln.split() for ln in buf.getvalue().splitlines())
                                  if g[:1] == ["G"] and g[2:4] == ["f", "f"] and "MinionPro-Cn" in g[11]]
        old = got[False, False]
        self.assertGreater(len(old), 0, "no f of MinionPro-Cn paired")
        self.assertEqual(got[True, False], old)           # for one character the window is the page glyph's quad
        flags = lambda v: sum(f == "1" for _, f, _ in v)
        self.assertGreater(flags(got[True, True]), flags(old), (flags(got[True, True]), flags(old)))   # b063d9f

if __name__ == "__main__":
    unittest.main()
