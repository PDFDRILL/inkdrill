"""tools/synthfixture.py: G1 every fixture composes in one column; G2 a bracketed display's delimiters grow to the
fraction and its truth holds SYM ( ) with \\left / \\right around the fraction; G4 a matrix; G5 \\biggl \\biggr;
G6 the gap between two displays. tools/synthdisplays.py: G1-G3 both kinds compose. Needs the TeX tree; skips
without."""
import os
import shutil
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))

HAVE_TEX = shutil.which("kpsewhich") is not None


@unittest.skipUnless(HAVE_TEX, "no TeX tree")
class Fixtures(unittest.TestCase):
    def setUp(self):
        import synthfixture as F
        from inkdrill import synth as S
        self.F, self.S = F, S

    def test_every_fixture_composes(self):
        for name, items in self.F.FIXTURES.items():
            pg = self.F.compose(items, self.S.Geo())
            displays = sum(it[0] != "text" for it in items)
            self.assertEqual(sum(k == "display" for k, *_ in pg.items), displays, name)

    def test_build_writes_the_given_page(self):
        pg = self.F.compose(self.F.FIXTURES["ns-limits"], self.S.Geo())
        truth = self.S.build(1, 72, self.S.Outlines(72), mix="fixture:ns-limits", pg=pg)[0]
        self.assertEqual([f["latex"] for f in truth["formulas"]], [it[1] for it in self.F.FIXTURES["ns-limits"]
                                                                   if it[0] == "display"])

    def test_brackets_grow_and_carry_left_right(self):
        pg = self.S.Page()
        (kind, box, latex, (fm,), _), = self.F._brackets(pg, "f =", "\\frac{a+b}{c-d}", "", self.F.PAREN, 3,
                                                          345 * 65536)
        self.assertEqual(latex, "f = \\left( \\frac{a+b}{c-d} \\right)")
        kids = [k["node"] for k in fm["mexpr"]["kids"]]
        syms = [(n["label"], n["style"]) for n in kids if n["kind"] == "SYM" and n["style"] in ("\\left", "\\right")]
        self.assertEqual(syms, [("(", "\\left"), (")", "\\right")])
        self.assertEqual([n["kind"] for n in kids][-2], "FRAC")
        plain = self.S._display_box(self.S.Page(), "f = ( \\frac{a+b}{c-d} )", None, 345 * 65536)[0][1]
        self.assertGreater(box.h + box.d, plain.h + plain.d)          # the brackets reach past a plain (


@unittest.skipUnless(HAVE_TEX, "no TeX tree")
class Matrices(unittest.TestCase):
    W = 345 * 65536

    def setUp(self):
        import synthfixture as F
        from inkdrill import synth as S
        self.F, self.S = F, S

    def _m(self, rows, lhs="G \\to g(z)", rest="", delims=None, number=3):
        (kind, box, latex, (fm,), _), = self.F._matrix(self.S.Page(), lhs, rows, rest, delims or self.F.PAREN,
                                                       number, self.W)
        return box, latex, fm

    def test_truth_is_the_delimiters_around_one_grid(self):
        box, latex, fm = self._m([["a", "\\frac{1}{n}"], ["b", "c"]], rest="z \\in U")
        self.assertEqual(latex, "G \\to g(z) \\begin{pmatrix}a & \\frac{1}{n} \\\\ b & c\\end{pmatrix}, \\quad z \\in U")
        kids = [k["node"] for k in fm["mexpr"]["kids"]]
        i = [n["kind"] for n in kids].index("GRID")
        self.assertEqual([(kids[i - 1]["label"], kids[i - 1]["style"]), (kids[i + 1]["label"], kids[i + 1]["style"])],
                         [("(", "\\left"), (")", "\\right")])
        g = kids[i]
        self.assertEqual([k["role"] for k in g["kids"]], ["cell", "cell", "rowend"] * 2)
        self.assertEqual([n["label"] for n in kids[i + 2:]], [",", "z", "\\in", "U"])
        self.assertEqual(fm["number"]["text"], "(3)")

    def test_rows_grow_the_box_and_brackets_name_bmatrix(self):
        two = self._m([["a", "b"], ["c", "d"]])[0]
        four = self._m([["a", "b"], ["c", "d"], ["e", "f"], ["g", "h"]], delims=self.F.BRACKET)
        self.assertIn("\\begin{bmatrix}", four[1])
        # rows on \\@arstrut touching: two more rows add 2 x (\\ht + \\dp of the strut) to the array, which the
        # delimiters then cover
        self.assertGreaterEqual((four[0].h + four[0].d) - (two.h + two.d), 2 * (self.S.STRUT_H + self.S.STRUT_D))

    def test_columns_are_centred_and_arraycolsep_apart(self):
        st = self.F.X.Setter(self.F.L.fonts("cm"))
        fm = {"kind": "display"}
        cells, arr = self.F._array(self.S.Page(), fm, [["a", "b"], ["aaa", "b"]])
        row = arr.list[0]
        kerns = [n.w for n in row.list if isinstance(n, self.F.Kern)]
        self.assertIn(2 * self.F.ARRAYCOLSEP, kerns)
        self.assertEqual(kerns[0], kerns[1])            # 'a' centred under 'aaa': equal kerns either side
        self.assertGreater(kerns[0], 0)
        self.assertEqual(arr.h - st.F.sy(self.F.X.D, 22), self.F.X.half(arr.h + arr.d))   # vcentred on the axis

    def test_overfull_is_none(self):
        self.assertIsNone(self.F._matrix(self.S.Page(), "", [["a"] * 40, ["b"] * 40], "", self.F.PAREN, 1, self.W))


@unittest.skipUnless(HAVE_TEX, "no TeX tree")
class Bigg(unittest.TestCase):
    def setUp(self):
        import synthfixture as F
        from inkdrill import synth as S
        self.F, self.S = F, S

    def _b(self, inner, bigg):
        (kind, box, latex, (fm,), _), = self.F._brackets(self.S.Page(), "F =", inner, "", self.F.PAREN, None,
                                                          345 * 65536, bigg=bigg)
        return box, latex, fm

    def test_the_size_is_fixed_and_named(self):
        small, latex, fm = self._b("a + b", True)
        self.assertEqual(latex, "F = \\biggl( a + b \\biggr)")
        styles = [k["node"]["style"] for k in fm["mexpr"]["kids"] if k["node"]["kind"] == "SYM"]
        self.assertIn("\\biggl", styles); self.assertIn("\\biggr", styles)
        tall, _, _ = self._b("\\frac{a}{\\frac{b}{c}}", True)
        grown, _, _ = self._b("a + b", False)
        self.assertGreater(small.h + small.d, grown.h + grown.d)     # \\biggl reaches past what a + b needs
        self.assertEqual(small.h + small.d >= 2 * self.S._scaled(self.S.STRUT_H, 78643), True)
        self.assertLessEqual(tall.d, small.d + self.F.BIGG)            # sanity: the frac sets, the size does not move


@unittest.skipUnless(HAVE_TEX, "no TeX tree")
class Gap(unittest.TestCase):
    def setUp(self):
        import synthfixture as F
        from inkdrill import synth as S
        self.F, self.S = F, S

    def _gaps(self, pt):
        items = [("text", "One line."), ("display", "a = b", 1), ("gap", pt), ("display", "c = \\sum_{k=1}^{n} d", 2)]
        pg = self.F.compose(items, self.S.Geo())
        d = [it for it in pg.items if it[0] == "display"]
        return d[1][4], d[0][1].d, d[1][1].h

    def test_the_skip_is_the_total_between_the_displays(self):
        S, PT = self.S, self.F.PT
        for pt in (10, 4, 0):
            gap, d, h = self._gaps(pt)
            self.assertEqual(gap, pt * PT + max(S.BASELINE - d - h, S.LINESKIP), pt)
        self.assertEqual(self._gaps(7)[0] - self._gaps(2)[0], 5 * PT)

    def test_a_gap_must_follow_a_display(self):
        with self.assertRaises(ValueError):
            self.F.compose([("text", "One line."), ("gap", 2), ("display", "a = b", 1)], self.S.Geo())


@unittest.skipUnless(HAVE_TEX, "no TeX tree")
class Sets(unittest.TestCase):
    def setUp(self):
        import random
        import synthdisplays as D
        from inkdrill import synth as S
        self.D, self.S, self.random = D, S, random

    def _page(self, kind, seed):
        r = self.random.Random(seed); r.faces = False; r.random()
        return self.D.compose(r, "en", kind, self.S.Geo("a4"))

    def test_matrix_pages_hold_matrices(self):
        n = 0
        for seed in (1, 2):
            pg = self._page("matrix", seed)
            mats = [it[3][0] for it in pg.items if it[0] == "display"]
            self.assertTrue(mats)
            for f in mats:
                self.assertRegex(f["latex"], r"\\begin\{[pb]matrix\}")
                rows = f["latex"].count("\\\\") + 1
                self.assertTrue(2 <= rows <= 5, f["latex"])
            n += sum(f["number"] is not None for f in mats)
        self.assertGreater(n, 0)

    def test_stacked_pages_hold_pairs_and_controls(self):
        pairs = controls = 0
        gaps = set()
        for seed in (1, 2, 3):
            pg = self._page("stacked", seed)
            items = pg.items
            for a, b in zip(items, items[1:]):
                if a[0] == "display" and b[0] == "display":           # no line between
                    pairs += 1
                    gaps.add((b[4] - max(self.S.BASELINE - a[1].d - b[1].h, self.S.LINESKIP)) // self.F_PT())
                    fa, fb = a[3][0], b[3][0]
                    self.assertIsNotNone(fa["number"]); self.assertIsNotNone(fb["number"])
                    self.assertRegex(fb["latex"], r"\\(sum|prod|bigcup)_|\\biggl")
            controls += sum(f["latex"].startswith("\\begin{aligned}") and f["latex"].count("\\\\") == 1
                            for f in (it[3][0] for it in pg.items if it[0] == "display"))
        self.assertGreater(pairs, 0); self.assertGreater(controls, 0)
        self.assertTrue(gaps <= set(self.D.GAPS), gaps)
        self.assertGreater(len(gaps), 1)

    def F_PT(self):
        return 65536


if __name__ == "__main__":
    unittest.main()
