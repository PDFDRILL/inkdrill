"""tools/bornsynth.py: G1 code by glyph name, a virtual font's packet; G2 truth px -> sp, page size. Needs the TeX
tree (kpsewhich), like tests/test_pdfwrite.py; skips without it."""
import os
import shutil
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))

HAVE_TEX = shutil.which("kpsewhich") is not None
PT = 65536


def truth(glyphs, rules=()):
    return {"page": {"dpi": 300, "width_px": 2550, "height_px": 3300}, "glyphs": list(glyphs), "rules": list(rules)}


@unittest.skipUnless(HAVE_TEX, "no TeX tree")
class Ops(unittest.TestCase):
    def setUp(self):
        import bornsynth as B
        self.B, self.codes = B, B.Codes(300)
        self.k = 300 / 72.27 / PT

    def test_a_glyph_is_set_by_the_code_its_name_has(self):
        g = {"font": "cmmi10", "size_pt": 10.0, "name": "alpha", "origin_px": [100 * self.k * PT, 50 * self.k * PT]}
        ops, w, h = self.B.ops_of(truth([g]), self.codes)
        (kind, ref, code, x, y), = ops
        self.assertEqual((kind, ref.name, ref.size, code, x, y), ("char", "cmmi10", 10 * PT, 11, 100 * PT, 50 * PT))
        self.assertEqual((w, h), (round(8.5 * 72.27 * PT), round(11 * 72.27 * PT)))   # letter at 72.27 pt/in

    def test_an_unnamed_glyph_raises(self):
        g = {"font": "cmr10", "size_pt": 10.0, "name": "no-such-glyph", "origin_px": [0, 0]}
        with self.assertRaises(ValueError):
            self.B.ops_of(truth([g]), self.codes)

    def test_a_rule_is_its_box(self):
        r = {"box_px": [10 * self.k * PT, 20 * self.k * PT, 30 * self.k * PT, 21 * self.k * PT]}
        ops, _, _ = self.B.ops_of(truth([], [r]), self.codes)
        self.assertEqual(ops, [("rule", 10 * PT, 21 * PT, 20 * PT, 1 * PT)])

    def test_a_virtual_glyph_becomes_its_base_glyphs(self):
        from inkdrill import vf as VF
        if VF.load("ptmr8t", 10 * PT) is None: self.skipTest("no ptmr8t.vf")
        g = {"font": "ptmr8t", "size_pt": 10.0, "name": "A", "origin_px": [0, 0]}
        ops, _, _ = self.B.ops_of(truth([g]), self.codes)
        self.assertTrue(ops and all(o[1].name != "ptmr8t" for o in ops))      # a real font, which pdfwrite can embed
        self.assertEqual([o[2] for o in ops], [65])


if __name__ == "__main__":
    unittest.main()
