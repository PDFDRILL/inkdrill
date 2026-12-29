"""tools/faceset.py's hermetic parts: glyph roles, the count guard, the Ghostscript oracle's profile fit, the finite
glue set reader, the histogram's ratios. The set itself needs pdflatex and gs and is not built here."""
import ast
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import faceset as F                      # noqa: E402
from inkdrill import pdfwrite as W       # noqa: E402


class Roles(unittest.TestCase):
    def test_every_role_fires_and_a_small_union_is_none(self):
        cases = [("newtx", "ntxexx", "summationdisplay.1", "bigop"), ("euler", "zeuex10", "integraldisplay", "int"),
                 ("libertinus", "libertinust1-mathex", "uni22C0.size1", "bigop"),
                 ("newtx", "ntxexx", "bracketleftBig", "delim-sized"),
                 ("fourier", "fourier-mex", "parenlefttp", "delim-piece"),
                 ("newtx", "ntxexx", "parenleftexA", "delim-piece"), ("newtx", "ntxexx", "bracketleftBigg", "delim-sized"),
                 ("libertinus", "libertinust1-mathex", "uni23A1", "delim-piece"),
                 ("libertinus", "libertinust1-mathex", "braceleft.size3", "delim-sized"),
                 ("fourier", "futr8t", "parenleft", "delim-plain"),
                 ("euler", "zeusm10", "union", None), ("euler", "zeusm10", "bracketleft", "delim-plain"),
                 ("newtx", "ntxmi", "x", None)]
        for face, font, name, want in cases:
            self.assertEqual(F.role(face, font, name), want, (face, font, name))

    def test_unicode_pieces_are_the_delimiter_range_only(self):
        self.assertTrue(F._unicode_piece("uni239B") and F._unicode_piece("uni23AD") and F._unicode_piece("uni23A5"))
        self.assertFalse(F._unicode_piece("uni23AE") or F._unicode_piece("uni239A") or F._unicode_piece("uni2211"))


def _g(role, x=0.0, name="x"):
    return {"role": role, "origin_px": [x, 0.0], "name": name}


class CountGuard(unittest.TestCase):
    D = {"latex": "\\sum_{i} a \\left( \\frac{b}{c} \\right) + [x]", "numbered": True}

    def test_a_stack_counts_once_and_the_source_is_met(self):
        gl = [_g("bigop"), _g("delim-piece", 5.0), _g("delim-piece", 5.0), _g("delim-piece", 9.0),
              _g("delim-plain"), _g("delim-plain"), _g(None)]
        F.count_guard(self.D, gl)

    def test_a_missing_delimiter_or_operator_is_refused(self):
        with self.assertRaises(ValueError):
            F.count_guard(self.D, [_g("bigop"), _g("delim-piece", 5.0), _g("delim-plain"), _g("delim-plain")])
        with self.assertRaises(ValueError):
            F.count_guard(self.D, [_g("delim-sized"), _g("delim-sized"), _g("delim-plain"), _g("delim-plain")])

    def test_the_generator_counts_operators_as_the_guard_does(self):
        for seed in range(300):
            r = random.Random(seed); r.faces = False
            latex, ops, dl = F.display(r)
            self.assertEqual(ops, len(F.SRCOP.findall(latex)), latex)
            self.assertGreaterEqual(len(F.SRCDELIM.findall(latex)), dl, latex)


def _page(w, h, rects):
    """a grey page, 255 paper, 0 ink in each [x0, y0, x1, y1)"""
    data = bytearray(b"\xff" * (w * h))
    for x0, y0, x1, y1 in rects:
        for j in range(y0, y1): data[j * w + x0:j * w + x1] = b"\x00" * (x1 - x0)
    return bytes(data)


class Oracle(unittest.TestCase):
    def test_ink_box(self):
        data = _page(40, 30, [(10, 5, 14, 20), (20, 12, 22, 13)])
        self.assertEqual(F.ink_box(data, 40, [0, 0, 40, 30]), [10, 5, 22, 20])
        self.assertEqual(F.ink_box(data, 40, [15, 0, 40, 30]), [20, 12, 22, 13])
        self.assertIsNone(F.ink_box(data, 40, [0, 22, 40, 30]))

    def test_a_placed_glyph_passes_and_a_moved_one_does_not(self):
        """gs at GS_ZOOM: a glyph whose outline box is [2.5, 3, 5, 8] page px is ink [10, 12, 20, 32) on the zoomed
        page; one row off (0.25 page px) is placement noise, a whole page px off is not"""
        z = F.GS_ZOOM
        g = {"ink_px": [2.5, 3.0, 5.0, 8.0], "role": "bigop"}
        for dy, ok in ((0, True), (1, True), (z, False)):
            gs = (60, 60, _page(60, 60, [(10, 12 + dy, 20, 32 + dy)]))
            line_d, role_d = F.gs_boxes([g], [{"glyphs": [0]}], gs)
            self.assertEqual(role_d <= F.GS_ROLE_LIMIT and line_d <= F.GS_LINE_LIMIT, ok, (dy, line_d, role_d))
        line_d, role_d = F.gs_boxes([g], [{"glyphs": [0]}], (60, 60, _page(60, 60, [])))
        self.assertGreater(role_d, F.GS_ROLE_LIMIT)


class FiniteGlue(unittest.TestCase):
    def test_a_finite_glue_set_is_read_and_an_order_kept(self):
        n = F._p_box_finite("\\hbox(6.76+2.165)x345.0, glue set 0.36328")
        self.assertEqual((n.glue_sign, n.glue_set, n.glue_order), (1, 0.36328, 0))
        n = F._p_box_finite("\\hbox(6.76+2.165)x345.0, glue set - 0.5, shifted 1.5")
        self.assertEqual((n.glue_sign, n.glue_set, n.glue_order, n.shift), (-1, 0.5, 0, W.sp("1.5")))
        n = F._p_box_finite("\\hbox(6.76+2.165)x345.0, glue set 201.59001fil")
        self.assertEqual((n.glue_sign, n.glue_order), (1, 1))
        n = F._p_box_finite("\\hbox(6.76+2.165)x345.0")
        self.assertEqual(n.glue_sign, 0)

    def test_pdfwrite_reads_no_finite_set_and_its_table_is_restored(self):
        """the reason for _p_box_finite, and that faceset's read leaves pdfwrite as it was"""
        self.assertEqual(W._p_box("\\hbox(6.76+2.165)x345.0, glue set 0.36328").glue_sign, 0)
        saved = W.ITEMS
        with self.assertRaises(FileNotFoundError):
            F.read_log(os.path.join(os.path.dirname(__file__), "no-such.log"))
        self.assertIs(W.ITEMS, saved)


class Ratios(unittest.TestCase):
    def test_c7s_measure(self):
        """ink height over the median line box of lines holding no display; a stack summed over its pieces"""
        t = {"lines": [{"box_px": [0, 0, 9, 20], "formula": None}, {"box_px": [0, 0, 9, 22], "formula": None},
                       {"box_px": [0, 0, 9, 24], "formula": None}, {"box_px": [0, 0, 9, 90], "formula": 0}],
             "glyphs": [{"formula": 0, "role": "bigop", "ink_px": [0, 10, 5, 43], "line": 3, "origin_px": [1, 0]},
                        {"formula": 0, "role": "delim-piece", "ink_px": [0, 0, 5, 20], "line": 3, "origin_px": [7, 0]},
                        {"formula": 0, "role": "delim-piece", "ink_px": [0, 20, 5, 44], "line": 3, "origin_px": [7, 0]},
                        {"formula": None, "role": "number", "ink_px": [0, 0, 5, 99], "line": 3, "origin_px": [9, 0]},
                        {"formula": None, "role": "delim-plain", "ink_px": [0, 0, 5, 99], "line": 0, "origin_px": [0, 0]}]}
        rr, med = F.ratios(t)
        self.assertEqual(med, 22)
        self.assertEqual(rr["bigop"], [33 / 22])
        self.assertEqual(sorted(rr["delim-piece"]), [20 / 22, 24 / 22])
        self.assertEqual(rr["delim-stack"], [44 / 22])
        self.assertNotIn("delim-plain", rr)


class Syntax(unittest.TestCase):
    def test_python_37(self):
        path = os.path.join(os.path.dirname(__file__), "..", "tools", "faceset.py")
        with open(path, encoding="utf-8") as fh:
            ast.parse(fh.read(), feature_version=(3, 7))


if __name__ == "__main__":
    unittest.main()
