"""unitscore: G1 the counts add up; G2 reached by a units line's region; G3 held, broken, merged, lost, noise by the
share T; G4 box_pt * dpi / 72 on the page. One hand-built page (72 dpi, so a point is a pixel) reaches every class."""
import collections
import json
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
    12 'w' lost under 13 '\\dot' held (neither joined nor split: its base is in no unit); 14 'z' unreported (in a
    text line with \\( \\) and no units)"""
    blocks = [(2, 2, 6, 8), (8, 2, 16, 8), (18, 2, 22, 8), (23, 2, 27, 8), (30, 2, 34, 8), (40, 20, 44, 26), None,
              (50, 2, 54, 8), (36, 4, 40, 8), (36, 1, 40, 3), (42, 4, 46, 8), (42, 1, 46, 3), (56, 4, 59, 8),
              (56, 1, 59, 3), (2, 20, 6, 26)]
    tex = ["a", "b", "c", "+", "x", "y", "\\bar", "T", "u", "\\tilde", "v", "\\hat", "w", "\\dot", "z"]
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
    unit = lambda x0, y0, x1, y1, lab="?": {"box_pt": [x0, y0, x1, y1], "cand": [[lab, 1.0]]}
    reading = {"pages": [{"units_frame": {"px": {"dpi": 72}}, "lines": [
        {"region": {"top_left_x": 0, "top_left_y": 0, "width": 60, "height": 15},
         "units": [unit(2, 2, 6, 8, "\\mathrm{a}"), unit(8, 2, 12, 8), unit(12, 2, 16, 8), unit(18, 2, 27, 8), unit(0, 9, 3, 10),
                   unit(2, 12, 30, 14), unit(36, 1, 40, 8, "u"), unit(42, 4, 46, 8, "V"),
                   unit(42, 1, 46, 3, "\\hat"), unit(56, 1, 59, 3, "\\dot")]},
        {"region": {"top_left_x": 38, "top_left_y": 18, "width": 10, "height": 10}, "units": []},
        {"region": {"top_left_x": 0, "top_left_y": 16, "width": 10, "height": 12}, "text": "t \\(z\\) t"}]}]}
    return truth, (W, H, bytes(own)), reading


class Classes(unittest.TestCase):
    def setUp(self):
        self.truth, self.owner, self.reading = page()
        self.sc, self.un = U.score_page(self.truth, self.owner, self.reading)

    def test_every_class_fires_once_where_it_was_built(self):
        a = self.sc["all"]
        self.assertEqual({f: a[f] for f in U.FIELDS},
                         {"maths": 15, "reached": 12, "unreported": 1, "not_reached": 1, "held": 9, "broken": 1, "merged": 2, "lost": 2,
                          "no_ink": 1, "accent_joined": 1, "accent_split": 1})
        self.assertEqual(dict(self.un), {"units": 10, "single": 8, "merged_units": 1, "noise": 1})
        self.assertEqual(self.sc["rule"]["held"], 1)

    def test_the_counts_add_up(self):
        for k, c in self.sc.items():
            self.assertEqual(c["maths"], c["reached"] + c["unreported"] + c["not_reached"] + c["no_ink"], k)
            self.assertEqual(c["reached"], c["held"] + c["broken"] + c["lost"], k)
        self.assertEqual(self.un["units"], self.un["single"] + self.un["merged_units"] + self.un["noise"])

    def test_classes_by_tex_math_codes(self):
        self.assertEqual(self.sc["binrel"]["merged"], 1)
        self.assertEqual(self.sc["letter"]["maths"], 9)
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
        self.assertEqual((sc["all"]["maths"], sc["all"]["not_reached"], sc["all"]["reached"]), (15, 14, 0))
        self.assertEqual(un["units"], 0)

    def test_the_frame_scales_points_to_page_pixels(self):
        r = {"pages": [{"units_frame": {"px": {"dpi": 400}}, "lines": [
            {"region": {"top_left_x": 400, "top_left_y": 800, "width": 400, "height": 400},
             "units": [{"box_pt": [72, 144, 144, 216]}]}]}]}
        (region, boxes, labels), = U.unit_lines(r, 175)
        self.assertEqual(labels, [""])                                          # a unit with no cand
        self.assertEqual(region, (175.0, 350.0, 350.0, 525.0))
        self.assertEqual(boxes, [(175.0, 350.0, 350.0, 525.0)])
        r["pages"][0]["lines"].append({"region": {"top_left_x": 400, "top_left_y": 800, "width": 400, "height": 400},
                                       "text": "a \\(x\\) b"})
        self.assertEqual(U.bare_maths_lines(r, 175), [(175.0, 350.0, 350.0, 525.0)])


class Gd3Units(unittest.TestCase):
    """G5: gd3 units' text form scores as the lines.json form does (400 dpi px on the page)"""
    def gd3_text(self, reading):
        out = ["F 0 CMR10 10"]
        u = 0
        for l, ln in enumerate((x for x in reading["pages"][0]["lines"] if "units" in x), 1):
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
        for c in a.values():                    # gd3's text holds no line text: unreported cannot be told there
            c["not_reached"] += c.pop("unreported", 0)
        drop = lambda d: {k: {f: n for f, n in v.items() if n and f not in U.G_FIELDS} for k, v in d.items()}
        self.assertEqual(drop(a), drop(b))
        self.assertEqual(ua, ub)

    def test_a_unit_on_a_line_with_no_region_is_refused(self):
        with self.assertRaises(ValueError): U.gd3_unit_lines("U 1 3 0 1 1 1 2 2", 72)


class LayerG(unittest.TestCase):
    """G8: a glyph one unit holds alone, its unit's label against the glyph's key"""
    def setUp(self):
        self.truth, self.owner, self.reading = page()
        self.conf = collections.Counter()
        self.sc, _ = U.score_page(self.truth, self.owner, self.reading, conf=self.conf)

    def test_right_case_wrong_fire_and_add_up(self):
        a = self.sc["all"]
        self.assertEqual((a["alone"], a["right"], a["case"], a["wrong"]), (6, 4, 1, 1))
        for k, c in self.sc.items():
            self.assertEqual(c["alone"], c["right"] + c["case"] + c["wrong"], k)
            self.assertLessEqual(c["alone"], c["held"], k)

    def test_the_confusions_and_the_spellings(self):
        self.assertEqual(self.conf[("v", "V")], 1)
        self.assertEqual(self.conf[("a", "a")], 1)                              # \mathrm{a} unwrapped
        self.assertEqual(self.conf[("-", "?")], 1)                              # the bar's key is its shape
        self.assertEqual(sum(self.conf.values()), 6)
        for a, b in (("\\leq", "\\le"), ("\\ast", "*"), ("\\mathbf{x}", "x"), ("'", "\\prime"), ("x", "x"),
                     ("\\bigl(", "("), ("\\Bigr)", ")"), ("\\bigg\\{", "\\{"), ("\\bar", "-"), ("\\big", "\\big"),
                     ("\\tilde", "\\tilde")):
            self.assertEqual(U.norm_label(a), b)
        self.assertEqual(U.glyph_key({"tex": "\\cos", "label": "o"}), "o")    # a function name: its letter
        self.assertEqual(U.glyph_key({"tex": "\\le", "label": "≤"}), "\\le")

    def test_groups_carry_no_label_and_score_no_g(self):
        self.assertEqual(U.gd3_unit_lines("L 1 text 0 0 9 9\nU 1 1 0 1 1 1 2 2", 72)[0][2], [None])


class Gd3Symbols(unittest.TestCase):
    """G7: `gd3 lines --hypotheses` symbols (bbox in px at 400 dpi) score as units do"""
    def test_symbols_score_as_units(self):
        truth, owner, reading = page()
        a, ua = U.score_page(truth, owner, reading)
        hyp = json.loads(json.dumps(reading))
        for pg in hyp["pages"]:
            pg.pop("units_frame")                                   # gd3's lines.json has none: 400 dpi page px
            for ln in pg["lines"]:
                ln["region"] = {k: v * 400 / 72.0 for k, v in ln["region"].items()}
                if "units" in ln:
                    ln["symbols"] = [{"c": u["cand"][0][0], "p": 1.0, "bbox": [v * 400 / 72.0 for v in u["box_pt"]]}
                                     for u in ln.pop("units")]
        b, ub = U.score_page(truth, owner, hyp)
        self.assertEqual(len(U.bare_maths_lines(hyp, 72)), 1)              # the \\( \\) text line, not a symbols line
        hyp["pages"][0]["lines"][0]["text"] = "\\[ x \\]"
        self.assertEqual(len(U.bare_maths_lines(hyp, 72)), 1)
        self.assertEqual({k: dict(v) for k, v in a.items()}, {k: dict(v) for k, v in b.items()})
        self.assertEqual(ua, ub)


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
            conf = collections.Counter()
            grows = U.rows(os.path.join(d, "set"), os.path.join(d, "rd"), "r1", layer="G", conf=conf)
            open(os.path.join(d, "rd", "p0001", "p0001.units"), "w").write("")
            with self.assertRaises(ValueError): U.rows(os.path.join(d, "set"), os.path.join(d, "rd"), "r1")
        alls = {r[0]: r for r in rows if r[2] == "all"}
        self.assertEqual(sorted(alls), ["ALL", "p0001", "p0002 (no reading)"])
        i = 3 + U.FIELDS.index("not_reached")
        self.assertEqual((alls["p0001"][i], alls["p0002 (no reading)"][i], alls["ALL"][i]), (1, 14, 15))
        self.assertEqual(alls["ALL"][3], 30)
        gall = [r for r in grows if r[0] == "ALL" and r[2] == "all"][0]
        self.assertEqual(len(gall), len(U.header("G")))
        self.assertEqual(gall[3:], [9, 6, 4, 1, 1])                         # held alone right case wrong (p0001 only)
        self.assertEqual(conf[("v", "V")], 1)
