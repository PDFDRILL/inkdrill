"""tools/synthfixture.py: G1 every fixture composes in one column; G2 a bracketed display's delimiters grow to the
fraction and its truth holds SYM ( ) with \\left / \\right around the fraction. Needs the TeX tree; skips without."""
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


if __name__ == "__main__":
    unittest.main()
