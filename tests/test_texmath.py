"""texmath + latexmath against TeX's own \\showbox (tests/fixtures/texmath-showbox.txt, recorded by
tools/texmath_fixture.py from hand-written sources), plus the arithmetic and refusals that need no font."""
from __future__ import annotations

import os
import shutil
import unittest

from inkdrill import kpse
from inkdrill import latexmath as L
from inkdrill import texmath as X
from tests import _showbox as B

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "texmath-showbox.txt")


def tree(nodes):
    out = []
    for n in nodes:
        if isinstance(n, X.Char): out.append(("char", (n.tag, n.c)))
        elif isinstance(n, X.Kern): out.append(("kern", n.w))
        elif isinstance(n, X.Glue): out.append(("glue", n.w))
        elif isinstance(n, X.Rule): out.append(("rule", (n.h, n.d, n.w)))
        elif isinstance(n, X.Box): out.append(("box", (n.kind, n.h, n.d, n.w, n.shift), tree(n.list)))
    return out


def tex_tree(nodes):
    out = []
    for n in nodes:
        if n[0] == "glue": out.append(("glue", n[1][0]))
        elif n[0] == "box": out.append(("box", n[1], tex_tree(n[2])))
        elif n[0] in ("char", "kern", "rule"): out.append((n[0], n[1]))
        else: out.append(n)
    return out


MATHPTMX = os.path.join(os.path.dirname(__file__), "fixtures", "mathptmx-showbox.txt")


def cases(kinds=("D", "T"), fixture=FIXTURE):
    out = []
    with open(fixture, encoding="utf-8") as fh: text = fh.read()
    for blk in text.split("%% ")[1:]:
        head, _, log = blk.partition("\n")
        style, src = head.split(" ", 1)
        if style not in kinds: continue
        w, h, d, nodes = B.boxes(log)[0]
        out.append((style, src, (w, h, d), tex_tree(nodes)))
    return out


def set_formula(src, style, family="cm"):
    return X.Setter(L.fonts(family)).mlist_to_hlist(L.parse(L.tokens(src)), X.D if style == "D" else X.T, True)


HAVE_TFM = bool(shutil.which("kpsewhich")) and len(kpse.which("cmmi10.tfm", "cmex7.tfm").split()) == 2


HAVE_MATHPTMX = HAVE_TFM and bool(kpse.which("zptmcm7m.tfm").strip())


@unittest.skipUnless(HAVE_MATHPTMX, "needs mathptmx's TFMs (kpsewhich zptmcm7m.tfm)")
class G2b_MathptmxTreesEqualTeX(unittest.TestCase):
    """the same sources under \\usepackage{mathptmx} (tests/fixtures/mathptmx-showbox.txt, tools/mathptmx_fixture.py):
    its four virtual families, its maths sizes 7.4 and 6 pt, its muskips"""
    def test_every_fixture_tree_equals_tex(self):
        bad, n = [], 0
        for style, src, outer, want in cases(fixture=MATHPTMX):
            got = tree(set_formula(src, style, "mathptmx")); n += 1
            if got != want: bad.append("%s %s\n   ours %s\n   TeX  %s" % (style, src, got, want))
            b = X.hpack(set_formula(src, style, "mathptmx"))
            if (b.w, b.h, b.d) != outer: bad.append("outer box of " + src)
        self.assertEqual(bad, [], "\n".join(bad[:5]))
        self.assertGreater(n, 140)

    def test_the_fixture_reaches_script_sizes_and_each_muskip(self):
        sizes, glue = set(), set()
        def walk(nodes):
            for nd in nodes:
                if nd[0] == "char": sizes.add(nd[1][0][-1])
                if nd[0] == "glue": glue.add(nd[1])
                if nd[0] == "box": walk(nd[2])
        for style, src, outer, want in cases(fixture=MATHPTMX): walk(want)
        mu = 655360 // 18                                      # math quad 10 pt at text size
        self.assertTrue({"0", "7", "6"} <= sizes, sizes)       # zptmcm7m10, ...7 (7.4 pt), ...6
        for m in (2, 4):                                       # thin and thick in mathptmx's values
            self.assertIn(X.mu_mult(mu, m * 65536), glue)
        self.assertIn(X.mu_mult(mu, 163840), glue)             # med 2.5mu


@unittest.skipUnless(HAVE_TFM, "needs the CM maths TFMs (kpsewhich cmmi10.tfm cmex7.tfm)")
class G2_TreesEqualTeX(unittest.TestCase):
    def test_every_fixture_tree_equals_tex(self):
        bad = []
        for style, src, outer, want in cases():
            got = tree(set_formula(src, style))
            if got != want: bad.append("%s %s\n   ours %s\n   TeX  %s" % (style, src, got, want))
        self.assertEqual(bad, [], "\n".join(bad[:5]))

    def test_the_outer_box_is_the_hpack_of_the_list(self):
        for style, src, outer, want in cases():
            b = X.hpack(set_formula(src, style))
            self.assertEqual((b.w, b.h, b.d), outer, src)

    def test_the_fixture_reaches_each_construct(self):
        """a construct the fixture does not contain is not tested by it: count them in TeX's own trees"""
        def walk(nodes, acc):
            for n in nodes:
                if n[0] == "rule": acc["fraction rule"] += 1
                if n[0] == "box":
                    if n[1][0] == "v" and any(c[0] == "rule" for c in n[2]): acc["fraction"] += 1
                    if n[1][0] == "v" and not any(c[0] == "rule" for c in n[2]): acc["vlist without rule"] += 1
                    if n[1][4] > 0: acc["shifted down"] += 1
                    if n[1][4] < 0: acc["shifted up"] += 1
                    walk(n[2], acc)
                if n[0] == "glue": acc["glue negative" if n[1] < 0 else "glue"] += 1
                if n[0] == "char" and n[1][0] == "cmex10": acc["cmex10"] += 1
                if n[0] == "char" and n[1][0].endswith("5"): acc["scriptscript"] += 1
        import collections
        acc = collections.Counter()
        for style, src, outer, want in cases(): walk(want, acc)
        for k in ("fraction", "vlist without rule", "shifted down", "shifted up", "glue", "glue negative", "cmex10",
                  "scriptscript"):
            self.assertGreater(acc[k], 0, k)


class G1_Arithmetic(unittest.TestCase):
    def test_half_rounds_odd_values_up_as_tex_does(self):
        self.assertEqual([X.half(v) for v in (4, 5, -4, -5, 1, -1, 0)], [2, 3, -2, -2, 1, 0, 0])

    def test_mu_mult_is_symmetric_in_sign(self):
        cur_mu = 655360 // 18 + 7
        for w in (3 * 65536, 5 * 65536, 65536 + 1):
            self.assertEqual(X.mu_mult(cur_mu, -w), -X.mu_mult(cur_mu, w))
        self.assertEqual(X.mu_mult(65536, 3 * 65536), 3 * 65536)          # 1 pt per mu: the width itself

    def test_hpack_and_vpack_dimensions(self):
        a = X.Box("h", 10, 7, 2); b = X.Box("h", 5, 3, 4); b.shift = 3
        h = X.hpack([a, X.Kern(4), b])
        self.assertEqual((h.w, h.h, h.d), (19, 7, 7))
        v = X.vpack([a, X.Kern(4), b])
        self.assertEqual((v.w, v.h, v.d), (10, 7 + 2 + 4 + 3, 4))
        self.assertEqual(X.vpack([X.Rule(X.RUNNING, 3, 0)]).w, 0)          # a running rule widens nothing

    def test_exact_hpack_records_its_fil_glue(self):
        g = X.Glue(0, 65536, 1, 65536, 1)
        b = X.hpack([g, X.Kern(10), X.Glue(0, 65536, 1, 65536, 1)], 30)
        self.assertEqual((b.w, b.glue), (30, (1, 1, 20 / 131072)))          # per stretch unit: 10 sp each glue


class G3_Refusals(unittest.TestCase):
    def test_accepted_and_refused(self):
        for src in ("x^{2}_{3}", "\\frac{a}{b}", "\\sum_{i}^{n}", "f''(x)", "\\log x", "a\\!b"):
            self.assertTrue(L.parse(L.tokens(src)), src)
        for src in ("x^{2}^{3}", "x_1_2", "\\mathcal{A}", "\\dfrac{a}{b}", "{a", "x^", "\\left(", "²", "x'^{2}'"):
            with self.assertRaises(X.Unsupported, msg=src): L.parse(L.tokens(src))

    def test_a_lone_ord_group_is_its_nucleus_and_two_are_an_mlist(self):
        one = L.parse(L.tokens("{x}"))[0]
        self.assertEqual((one.nuc[:3], one.nuc[3].tok), (("char", 1, ord("x")), "x"))
        two = L.parse(L.tokens("{xy}"))[0]
        self.assertEqual(two.nuc[0], "mlist")
        sup = L.parse(L.tokens("x^{y}"))[0].sup
        self.assertEqual((sup[:3], sup[3].tok), (("char", 1, ord("y")), "y"))


if __name__ == "__main__":
    unittest.main()
