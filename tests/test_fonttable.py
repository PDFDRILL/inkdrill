"""fonttable: G1 every code 33-126 and fi fl ff, or listed as lacking; G2 synth's files and fields; G3 the checks
(owned, unshared, inside the cell) fire and hold; G4 the seed decides the bytes. At 100 dpi to keep the suite fast."""
import unittest

from inkdrill import fonttable as F
from inkdrill import kpse
from inkdrill import synth as S

HAVE = bool(kpse.which("cmr10.tfm").strip()) and bool(kpse.which("cmmi7.tfm").strip())


@unittest.skipUnless(HAVE, "needs the CM TFMs and Type 1 fonts")
class Table(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ol = S.Outlines(100)
        cls.cmr = F.build("cmr10", 10, 100, "ibm1", 7, cls.ol)
        cls.cmmi = F.build("cmmi7", 7, 100, "ibm1", 7, cls.ol)

    def test_every_code_and_ligature_repeats(self):
        t = self.cmr[0]
        self.assertEqual(len(t["glyphs"]), 97 * F.REPEATS)
        self.assertEqual(t["page"]["lacks"], [])
        names = {g["name"] for g in t["glyphs"] if g["tex"] in ("fi", "fl", "ff")}
        self.assertEqual(names, {"fi", "fl", "ff"})
        for what in ("A", "z", "~", "!", "fi"):
            self.assertEqual(sum(g["tex"] == what for g in t["glyphs"]), F.REPEATS, what)
        self.assertEqual(sorted({g["repeat"] for g in t["glyphs"]}), list(range(F.REPEATS)))

    def test_a_maths_font_lists_the_ligatures_it_lacks(self):
        t = self.cmmi[0]
        self.assertEqual(t["page"]["lacks"], ["fi", "fl", "ff"])
        self.assertEqual(len(t["glyphs"]), 94 * F.REPEATS)
        self.assertEqual({g["face"] for g in t["glyphs"]}, {"italic"})

    def test_the_checks_hold_and_the_files_are_synths(self):
        for page in (self.cmr, self.cmmi):
            t, w, h, clean, scan, own = page
            c = t["page"]["checks"]
            self.assertEqual((c["ink_unowned"], c["shared"], c["outside_cell"]), (0, 0, 0))
            self.assertGreater(c["ink_px"], 1000)
            self.assertEqual((len(clean), len(scan), len(own)), (w * h,) * 3)
            self.assertNotEqual(clean, scan)
            self.assertEqual(t["page"]["mix"], "fonttable")
            for k in ("ink_px", "adv_px", "origin_px", "label", "name", "tex", "font", "size_pt", "face", "mode",
                      "line", "ink_px_count", "shared_px_count", "cell_px"):
                self.assertIn(k, t["glyphs"][0], k)

    def test_the_repeats_sample_the_pixel_grid(self):
        """repeat r sits r * PHASE mod 1 px (x) and 2 r * PHASE mod 1 px (y) off its cell's own origin: asserted on
        the offset itself, since the cells' fractional positions alone already vary origin_px mod 1"""
        k = self.ol.k
        for g in self.cmr[0]["glyphs"]:
            c, r = g["cell_px"], g["repeat"]
            cw, ch = c[2] - c[0], c[3] - c[1]
            self.assertAlmostEqual(g["origin_px"][0] - c[0] - 0.15 * cw, (r * F.PHASE) % 1.0, places=6)
            self.assertAlmostEqual(g["origin_px"][1] - c[1] - 0.6 * ch, (r * F.PHASE * 2) % 1.0, places=6)
        xs = {round(g["origin_px"][0] - g["cell_px"][0], 3) for g in self.cmr[0]["glyphs"] if g["tex"] == "A"}
        self.assertEqual(len(xs), F.REPEATS)

    def test_the_cell_check_fires(self):
        g = dict(self.cmr[0]["glyphs"][0])
        self.assertEqual(F.checks([g], b"")["outside_cell"], 0)
        g["ink_px"] = [g["cell_px"][0] - 0.5] + g["ink_px"][1:]
        self.assertEqual(F.checks([g], b"")["outside_cell"], 1)
        g = dict(self.cmr[0]["glyphs"][0], shared_px_count=3)
        self.assertEqual(F.checks([g], b"")["shared"], 1)

    def test_the_seed_decides_the_bytes(self):
        again = F.build("cmmi7", 7, 100, "ibm1", 7, self.ol)
        self.assertEqual(again[0], self.cmmi[0])
        self.assertEqual((again[3], again[4]), (self.cmmi[3], self.cmmi[4]))
        other = F.build("cmmi7", 7, 100, "ibm1", 8, self.ol)
        self.assertNotEqual(other[4], self.cmmi[4])

    def test_autoinst_t1_is_t1(self):
        self.assertIsNone(S._encoding_font("DejaVuSerif-tlf-t1"))
        self.assertIsNone(S._encoding_font("ptmr8t"))
        with self.assertRaises(ValueError): S._encoding_font("DejaVuSerif-tlf-xy")


class Courier(unittest.TestCase):
    @unittest.skipUnless(HAVE and bool(kpse.which("pcrr8t.tfm").strip()), "needs Courier (pcrr8t)")
    def test_a_monospace_face_lacks_the_ligatures_and_every_cell_holds(self):
        t = F.build("pcrr8t", 10, 100, "ibm1", 3)[0]
        self.assertEqual(t["page"]["lacks"], ["fi", "fl", "ff"])
        self.assertEqual(len(t["glyphs"]), 94 * F.REPEATS)
        c = t["page"]["checks"]
        self.assertEqual((c["ink_unowned"], c["shared"], c["outside_cell"]), (0, 0, 0))
        widths = {round(g["adv_px"][2] - g["adv_px"][0], 6) for g in t["glyphs"]}
        self.assertEqual(len(widths), 1)                                   # monospaced: one advance

    def test_only_refuses_a_font_it_does_not_know(self):
        with self.assertRaises(SystemExit): F.main(["unused", "--only", "Comic"])
