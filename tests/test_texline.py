"""texline against TeX's \\showbox of hand-written text lines (the X cases of tests/fixtures/texmath-showbox.txt,
recorded by tools/texmath_fixture.py), and the refusals."""
from __future__ import annotations

import collections
import os
import unittest

from inkdrill import kpse
from tests import _showbox as B
from tests.test_texmath import tex_tree

from inkdrill import texline as T
from inkdrill import texmath as X
from tests.test_texmath import HAVE_TFM, cases, tree


def drop_whatsits(nodes):
    return [n for n in nodes if not (n[0] == "?" and n[1].startswith(("\\discretionary", "\\pdfcolorstack")))]


@unittest.skipUnless(HAVE_TFM, "needs the CM and EC TFMs")
class G1_TextTreesEqualTeX(unittest.TestCase):
    def test_every_text_case_equals_tex(self):
        bad = []
        for style, src, outer, want in cases(("X",)):
            got = tree(T.hlist(src))
            if got != drop_whatsits(want): bad.append("%s\n   ours %s\n   TeX  %s" % (src, got, want))
        self.assertEqual(bad, [], "\n".join(bad[:4]))

    def test_the_fixture_reaches_ligatures_boundary_kerns_and_sentence_space(self):
        """each mechanism must occur in TeX's own trees, or the comparison does not test it"""
        f = T.font(); acc = collections.Counter()
        for style, src, outer, want in cases(("X",)):
            for n in want:
                if n[0] == "char" and n[1][1] < 32: acc["ligature"] += 1
                if n[0] == "kern": acc["kern"] += 1
                if n[0] == "glue" and n[1] == f.param[2] + f.param[7]: acc["sentence space"] += 1
                if n[0] == "char" and n[1][1] >= 128: acc["T1 upper half"] += 1
                if n[0] == "box": acc["maths box"] += 1
        for k in ("ligature", "kern", "sentence space", "T1 upper half", "maths box"):
            self.assertGreater(acc[k], 0, k)


TIMES = os.path.join(os.path.dirname(__file__), "fixtures", "times-showbox.txt")
HAVE_TIMES = HAVE_TFM and bool(kpse.which("ptmr8t.tfm").strip())


def times_cases():
    with open(TIMES, encoding="utf-8") as fh: text = fh.read()
    out = []
    for blk in text.split("%% X ")[1:]:
        src, _, log = blk.partition("\n")
        out.append((src, tex_tree(B.boxes(log)[0][3])))
    return out


@unittest.skipUnless(HAVE_TIMES, "needs the Times TFMs (kpsewhich ptmr8t.tfm)")
class G4_TimesTreesEqualTeX(unittest.TestCase):
    """\\usepackage{times}: the same lines set in ptmr8t (tests/fixtures/times-showbox.txt, tools/times_fixture.py)"""
    def test_every_times_case_equals_tex(self):
        bad = []
        for src, want in times_cases():
            got = tree(T.hlist(src, text="ptmr8t"))
            if got != drop_whatsits(want): bad.append("%s\n   ours %s\n   TeX  %s" % (src, got, want))
        self.assertEqual(bad, [], "\n".join(bad[:4]))

    def test_the_fixture_reaches_times_ligatures_kerns_and_sentence_space(self):
        f = T.font("ptmr8t"); acc = collections.Counter()
        for src, want in times_cases():
            for n in want:
                if n[0] == "char" and n[1][1] in (27, 28, 29, 30, 31): acc["f-ligature"] += 1
                if n[0] == "kern": acc["kern"] += 1
                if n[0] == "glue" and n[1] == f.param[2] + f.param[7]: acc["sentence space"] += 1
                if n[0] == "char" and n[1][1] >= 128: acc["T1 upper half"] += 1
        for k in ("f-ligature", "kern", "sentence space", "T1 upper half"):
            self.assertGreater(acc[k], 0, k)

    def test_an_unknown_text_font_is_refused(self):
        with self.assertRaises(X.Unsupported): T.hlist("x", text="ptmb8t")


@unittest.skipUnless(HAVE_TFM, "needs the CM and EC TFMs")
class G3_Refusals(unittest.TestCase):
    def test_accepted_and_refused(self):
        for src in ("Größe", "don’t", "a~b", "R\\&D", "x \\(y\\) z"):
            self.assertTrue(T.hlist(src), src)
        for src in ("雷", "Э", "ə", "\\textbf{x}", "a & b", "50%", "\\fontencoding{T1}", "x^2", "\\(x", "22}-", "a{b", "a}b{c"):
            with self.assertRaises(X.Unsupported, msg=src): T.hlist(src)


if __name__ == "__main__":
    unittest.main()
