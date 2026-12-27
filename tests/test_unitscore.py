"""unitscore: G1 the counts add up; G2 reached by a units line's region; G3 held, broken, merged, lost, noise by the
share T; G4 box_pt * dpi / 72 on the page. One hand-built page (72 dpi, so a point is a pixel) reaches every class."""
import os
import tempfile
import unittest

from inkdrill import unitscore as U

W, H = 60, 30


def page():
    """glyphs (owner value k+1), each a filled block [x0, y0, x1, y1) in px:
    0 'a' held; 1 'b' broken (two units, half each); 2 'c' and 3 '+' merged in one unit; 4 'x' lost (in the region,
    no unit); 5 'y' not reached (outside every region); 6 '\\bar' no ink (owns no pixel); 7 'T' a text glyph;
    8 'u' under 9 '\\tilde', one unit (accent_joined); 10 'v' under 11 '\\hat', a unit each (accent_split);
    12 'w' lost under 13 '\\dot' held (neither joined nor split: its base is in no unit)"""
    blocks = [(2, 2, 6, 8), (8, 2, 16, 8), (18, 2, 22, 8), (23, 2, 27, 8), (30, 2, 34, 8), (40, 20, 44, 26), None,
              (50, 2, 54, 8), (36, 4, 40, 8), (36, 1, 40, 3), (42, 4, 46, 8), (42, 1, 46, 3), (56, 4, 59, 8),
              (56, 1, 59, 3)]
    tex = ["a", "b", "c", "+", "x", "y", "\\bar", "T", "u", "\\tilde", "v", "\\hat", "w", "\\dot"]
    own = bytearray(2 * W * H)
    glyphs = []
    for k, (b, t) in enumerate(zip(blocks, tex)):
        if b:
            for j in range(b[1], b[3]):
                for i in range(b[0], b[2]): own[2 * (j * W + i) + 1] = k + 1
        glyphs.append({"tex": t, "mode": "text" if t == "T" else "math",
                       "ink_px": [b[0], b[1], b[2], b[3]] if b else [10, 1, 12, 1.5]})
    for j in (12, 13):                                   # a fraction bar, rule 0: owner value G + 1, held by a unit
        for i in range(2, 30): own[2 * (j * W + i) + 1] = len(glyphs) + 1
    sym = lambda k: {"kind": "SYM", "kids": [], "glyphs": [k]}
    acc = lambda b, a: {"kind": "ACCENT", "kids": [{"role": "base", "node": sym(b)}, {"role": "accent", "node": sym(a)}]}
    formulas = [{"mexpr": {"kind": "ROW", "kids": [{"role": "item", "node": acc(8, 9)}, {"role": "item", "node": acc(10, 11)},
                                                   {"role": "item", "node": acc(12, 13)}]}}]
    truth = {"page": {"dpi": 72}, "glyphs": glyphs, "rules": [{"box_px": [2, 12, 30, 14]}], "formulas": formulas}
    unit = lambda x0, y0, x1, y1: {"box_pt": [x0, y0, x1, y1], "cand": [["?", 1.0]]}
    reading = {"pages": [{"units_frame": {"px": {"dpi": 72}}, "lines": [
        {"region": {"top_left_x": 0, "top_left_y": 0, "width": 60, "height": 15},
         "units": [unit(2, 2, 6, 8), unit(8, 2, 12, 8), unit(12, 2, 16, 8), unit(18, 2, 27, 8), unit(0, 9, 3, 10),
                   unit(2, 12, 30, 14), unit(36, 1, 40, 8), unit(42, 4, 46, 8), unit(42, 1, 46, 3),
                   unit(56, 1, 59, 3)]},
        {"region": {"top_left_x": 38, "top_left_y": 18, "width": 10, "height": 10}, "units": []}]}]}
    return truth, (W, H, bytes(own)), reading


class Classes(unittest.TestCase):
    def setUp(self):
        self.truth, self.owner, self.reading = page()
        self.sc, self.un = U.score_page(self.truth, self.owner, self.reading)

    def test_every_class_fires_once_where_it_was_built(self):
        a = self.sc["all"]
        self.assertEqual({f: a[f] for f in U.FIELDS},
                         {"maths": 14, "reached": 12, "not_reached": 1, "held": 9, "broken": 1, "merged": 2, "lost": 2,
                          "no_ink": 1, "accent_joined": 1, "accent_split": 1})
        self.assertEqual(dict(self.un), {"units": 10, "single": 8, "merged_units": 1, "noise": 1})
        self.assertEqual(self.sc["rule"]["held"], 1)

    def test_the_counts_add_up(self):
        for k, c in self.sc.items():
            self.assertEqual(c["maths"], c["reached"] + c["not_reached"] + c["no_ink"], k)
            self.assertEqual(c["reached"], c["held"] + c["broken"] + c["lost"], k)
        self.assertEqual(self.un["units"], self.un["single"] + self.un["merged_units"] + self.un["noise"])

    def test_classes_by_tex_math_codes(self):
        self.assertEqual(self.sc["binrel"]["merged"], 1)
        self.assertEqual(self.sc["letter"]["maths"], 8)
        self.assertEqual(self.sc["accent"]["no_ink"], 1)
        self.assertEqual((self.sc["accent"]["accent_joined"], self.sc["accent"]["accent_split"]), (1, 1))
        self.assertEqual(U.accent_bases(self.truth), {10: {9}, 12: {11}, 14: {13}})
        for t, c in (("a", "letter"), ("7", "digit"), ("\\alpha", "greek"), ("\\Gamma", "greek"), ("=", "binrel"),
                     ("(", "delim"), ("\\sum", "bigop"), ("\\tilde", "accent"), ("\\sin", "func"), ("\\lim", "func"), (",", "punct"),
                     ("\\int", "bigop"), ("\\foo", "other")):
            self.assertEqual(U.glyph_class(t), c, t)

    def test_the_share_threshold_decides(self):
        sc, _ = U.score_page(self.truth, self.owner, self.reading, t=0.6)
        self.assertEqual((sc["all"]["broken"], sc["all"]["lost"]), (0, 3))      # 'b' half in each: held by neither (+x, w)

    def test_not_reached_is_never_dropped_and_no_reading_reaches_nothing(self):
        sc, un = U.score_page(self.truth, self.owner, None)
        self.assertEqual((sc["all"]["maths"], sc["all"]["not_reached"], sc["all"]["reached"]), (14, 13, 0))
        self.assertEqual(un["units"], 0)

    def test_the_frame_scales_points_to_page_pixels(self):
        r = {"pages": [{"units_frame": {"px": {"dpi": 400}}, "lines": [
            {"region": {"top_left_x": 400, "top_left_y": 800, "width": 400, "height": 400},
             "units": [{"box_pt": [72, 144, 144, 216]}]}]}]}
        (region, boxes), = U.unit_lines(r, 175)
        self.assertEqual(region, (175.0, 350.0, 350.0, 525.0))
        self.assertEqual(boxes, [(175.0, 350.0, 350.0, 525.0)])


class Gd3Units(unittest.TestCase):
    """G5: gd3 units' text form scores as the lines.json form does (400 dpi px on the page)"""
    def gd3_text(self, reading):
        out = ["F 0 CMR10 10"]
        u = 0
        for l, ln in enumerate(reading["pages"][0]["lines"], 1):
            rg = ln["region"]; s = 400 / 72.0
            out.append("L %d math %g %g %g %g" % (l, rg["top_left_x"] * s, rg["top_left_y"] * s,
                                                  (rg["top_left_x"] + rg["width"]) * s, (rg["top_left_y"] + rg["height"]) * s))
            for un in ln["units"]:
                u += 1; out.append("U %d %d 0 1 %s" % (u, l, " ".join("%g" % (v * s) for v in un["box_pt"])))
        return "\n".join(out + ["PF 0", "S units %d" % u])

    def test_the_text_form_scores_as_the_json_form(self):
        truth, owner, reading = page()
        a, ua = U.score_page(truth, owner, reading)
        b, ub = U.score_page(truth, owner, self.gd3_text(reading))
        self.assertEqual({k: dict(v) for k, v in a.items()}, {k: dict(v) for k, v in b.items()})
        self.assertEqual(ua, ub)

    def test_a_unit_on_a_line_with_no_region_is_refused(self):
        with self.assertRaises(ValueError): U.gd3_unit_lines("U 1 3 0 1 1 1 2 2", 72)


class Rows(unittest.TestCase):
    def test_rows_read_a_set_and_its_readings_and_total(self):
        truth, (w, h, own), reading = page()
        import json
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            for p in ("p0001", "p0002"):
                os.makedirs(os.path.join(d, "set", p)); os.makedirs(os.path.join(d, "rd", p, "deep"))
                json.dump(truth, open(os.path.join(d, "set", p, "truth.json"), "w"))
                with open(os.path.join(d, "set", p, "owner.pgm"), "wb") as fh:
                    fh.write(b"P5\n%d %d\n65535\n" % (w, h) + own)
            json.dump(reading, open(os.path.join(d, "rd", "p0001", "deep", "p0001.lines.json"), "w"))
            rows = U.rows(os.path.join(d, "set"), os.path.join(d, "rd"), "r1")
            open(os.path.join(d, "rd", "p0001", "p0001.units"), "w").write("")
            with self.assertRaises(ValueError): U.rows(os.path.join(d, "set"), os.path.join(d, "rd"), "r1")
        alls = {r[0]: r for r in rows if r[2] == "all"}
        self.assertEqual(sorted(alls), ["ALL", "p0001", "p0002 (no reading)"])
        i = 3 + U.FIELDS.index("not_reached")
        self.assertEqual((alls["p0001"][i], alls["p0002 (no reading)"][i], alls["ALL"][i]), (1, 13, 14))
        self.assertEqual(alls["ALL"][3], 28)
