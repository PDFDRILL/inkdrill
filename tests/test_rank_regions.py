"""tools/rank_regions.py: a region's text agreement and each finding's class"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import rank_regions as R  # noqa: E402


def g(ch="x", chb=None, sa="xi", sb="xi", font="CMMI10", place="0.000", kind="g"):
    """a G line split on blanks: G L<i> A B equal xor solid piece flag sa sb font x0 y0 x1 y1 place kind"""
    return ["G", "L3", ch, ch if chb is None else chb, "1", "90", "20", "40", "1", sa, sb, font,
            "1", "2", "3", "4", place, kind]


class Agreement(unittest.TestCase):

    def test_an_unknown_page_glyph_is_no_other_character(self):
        # lasy's \\rhd named a3 has no Unicode on the page (wkolbe-97: lib:5ff8fa17ee85 p6 lost 21 lines to it)
        self.assertTrue(R.agrees([g("&#xfffd;", "&#x22b3;")], 0))
        self.assertFalse(R.agrees([g("a", "b")], 0))
        self.assertFalse(R.agrees([g()], 1), "an unpaired glyph on the line")
        self.assertFalse(R.agrees([], 0))


class Classes(unittest.TestCase):

    def test_every_class_fires(self):
        self.assertEqual(R.classify(g("&#x239b;"), 1, 10), "piece")
        self.assertEqual(R.classify(g("&#x20d7;"), 1, 10), "overstrike")
        self.assertEqual(R.classify(g(place="0.700"), 1, 10), "placement")
        self.assertEqual(R.classify(g(kind="s", sb="-"), 1, 10), "style (reader)")
        self.assertEqual(R.classify(g(font="ABCDEF+Optima-Bold"), 1, 10), "non-TeX font")
        self.assertEqual(R.classify(g(sb="x"), 1, 10), "maths face")
        self.assertEqual(R.classify(g(), 8, 10), "line size")
        self.assertEqual(R.classify(g(), 1, 10), "shape")

    def test_an_obfuscated_name_is_read_bare(self):
        self.assertEqual(R.bare("ABCDEF+VnlgnrCtgyqnPxckwgMxhvywHdsvfjTimes-Roman"), "Times-Roman")
        self.assertEqual(R.family("NimbusRomNo9L-Regu"), "NimbusRomNo9L")
        self.assertEqual(R.bare("HkdspqLpfnkjKhtxrsTimes-Italic"), "Times-Italic", "18 letters")
        self.assertEqual(R.bare("QjvvnhCMR10"), "CMR10", "6 letters")
        self.assertEqual(R.bare("ByndwfRxkskhYvqlvsCMMI10"), "CMMI10")
        self.assertEqual(R.bare("MinionPro-Regular"), "MinionPro-Regular", "a real name keeps its first word")
        self.assertEqual(R.bare("FormataOTF-Md"), "FormataOTF-Md")


if __name__ == "__main__":
    unittest.main()
