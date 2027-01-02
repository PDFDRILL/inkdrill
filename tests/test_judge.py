"""inkcmp judge (inkdrill/judge.py, bin/inkcmp-judge): a born-digital page and its own reading judge clean;
single-letter plants in the reading are each flagged at the frozen threshold.

The page is made here. pdflatex sets eight lines of plain text in Computer Modern. The reading is a
MathPix-shaped lines.json: one region per printed line (pdftotext -bbox-layout, CropBox px at 200 dpi),
holding the source text of that line. Needs pdflatex, mutool, pdftoppm, pdfinfo and pdftotext; skips when
any of them is missing.
"""
import inspect
import collections
import contextlib
import copy
import glob
import io
import itertools
import json
import random
import math
import os
import re
import time
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from inkdrill import cellshape, judge, ownfont, raster, rects, scanjudge, setter, tool

TOOLS = ("pdflatex", "mutool", "pdftoppm", "pdfinfo", "pdftotext")
LINES = [
    "The judge renders each line of a reading in place",
    "and compares the ink of every glyph with the page",
    "at its own origin, so a single wrong letter shows",
    "as a residual that clean glyphs never reach here.",
    "Numbers like 2024 and 31 belong to the same test,",
    "with capitals such as Hilbert, Killing and Noether",
    "beside lowercase words: brief, hold, under, rather.",
    "Eight lines are enough for the plants to land well.",
]
PLANTS = [("b", "d"), ("l", "1"), ("n", "u"), ("e", "c"), ("h", "b"), ("r", "t")]
THIN = {("e", "c"), ("n", "u")}   # thin-stroke plants: a crossbar or a hairline join, 2-3 px at 400 dpi
WORD = re.compile(r'<line xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">')


def plant(text, old, new):
    """replace `old` inside the first word of >= 4 lowercase letters that holds it"""
    for m in re.finditer(r"(?<![\\\w])[a-z]{4,}", text):
        if old in m.group(0):
            p = m.start() + m.group(0).index(old)
            return text[:p] + new + text[p + 1:]
    return None


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class JudgeBornDigital(unittest.TestCase):
    ROUTE = "render"

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-")
        d = cls.tmp.name
        tex = ("\\documentclass[10pt]{article}\n\\usepackage[margin=2.5cm]{geometry}\n\\pagestyle{empty}\n"
               "\\begin{document}\n\\noindent\\raggedright\n" + "\\\\\n".join(LINES) + "\n\\end{document}\n")
        with open(os.path.join(d, "page.tex"), "w") as fh:
            fh.write(tex)
        subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                       capture_output=True, check=True)
        cls.pdf = os.path.join(d, "page.pdf")
        x = subprocess.run(["pdftotext", "-bbox-layout", cls.pdf, "-"], capture_output=True, text=True,
                           check=True).stdout
        boxes = [tuple(float(v) for v in m) for m in WORD.findall(x)]
        assert len(boxes) == len(LINES), boxes
        wpt, hpt = judge.page_size(cls.pdf, 1)
        k = 200 / 72
        cls.doc = {"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k), "lines": [
            {"type": "text", "text": t, "region": {"top_left_x": int(b[0] * k) - 2, "top_left_y": int(b[1] * k) - 2,
                                                  "width": int((b[2] - b[0]) * k) + 4,
                                                  "height": int((b[3] - b[1]) * k) + 4}}
            for t, b in zip(LINES, boxes)]}]}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_judge(self, doc, name):
        lj = os.path.join(self.tmp.name, name + ".lines.json")
        with open(lj, "w") as fh:
            json.dump(doc, fh)
        wd = os.path.join(self.tmp.name, name)
        os.makedirs(wd)
        out = io.StringIO()
        res = judge.judge(self.pdf, 1, lj, wd, out=out, route=self.ROUTE)
        rows = [ln.split() for ln in out.getvalue().splitlines() if ln.startswith("G ")]
        return res, rows

    def test_clean_reading_has_no_flag(self):
        res, rows = self.run_judge(self.doc, "clean")
        self.assertEqual(res["lines"], len(LINES))
        self.assertGreater(len(rows), 300)
        self.assertTrue(all(r[4] == "1" for r in rows), "every glyph pairs with an equal one")
        worst = max(int(r[6]) for r in rows)
        self.assertLess(worst, judge.THRESHOLD, f"a clean glyph reached solid {worst}")
        self.assertEqual(res["flagged"], 0)

    def planted_run(self):
        if "_planted" not in self.__class__.__dict__:
            doc = copy.deepcopy(self.doc)
            planted = []
            for i, ln in enumerate(doc["pages"][0]["lines"]):
                for j in range(len(PLANTS)):     # the first kind, from line i's own on, that the line holds
                    old, new = PLANTS[(i + j) % len(PLANTS)]
                    t = plant(ln["text"], old, new)
                    if t:
                        ln["text"] = t
                        planted.append((old, new))
                        break
            self.__class__._planted = (planted,) + self.run_judge(doc, "planted")
        return self.__class__._planted

    def test_plants_flagged_except_thin_strokes(self):
        """Every plant is flagged at threshold 7, except e->c, the open thin-stroke miss (contract unit 5, the 9 pt
        miss). Here it is the 10 pt CM crossbar, solid 4. All 7 other plants and nothing else are flagged."""
        planted, res, rows = self.planted_run()
        self.assertEqual(len(planted), len(LINES))
        diff = [r for r in rows if r[4] == "0"]
        self.assertEqual(len(diff), len(planted), "each plant pairs as a one-glyph replace")
        missed = [(r[2], r[3]) for r in diff if r[8] != "1"]
        self.assertTrue(set(missed) <= THIN, f"a plant outside the thin-stroke class was missed: {missed}")
        self.assertLessEqual(len(missed), 1)
        self.assertEqual(res["flagged"], len(planted) - len(missed), "only plants are flagged")

    @unittest.expectedFailure
    def test_every_plant_is_flagged(self):
        """The goal. It fails today on e->c, the thin-stroke miss. A fix turns this into an unexpected success."""
        _, _, rows = self.planted_run()
        self.assertEqual([(r[2], r[3], r[6]) for r in rows if r[4] == "0" and r[8] != "1"], [])

    def test_findings_carry_their_place_on_the_page(self):
        """G and U lines end in a glyph's quad box in the R lines' frame (the page at 400 dpi): the page glyph's for G
        and side-A U lines, the rendered glyph's carried into the page for side-B U lines. Every box lies inside its
        line's region (board_run attributes a finding to a MathPix region by this place, not by its line)."""
        doc = copy.deepcopy(self.doc)
        lines = doc["pages"][0]["lines"]
        lines[0]["text"] = lines[0]["text"].replace(" ", " a ", 1)         # an invented word: side-B U lines
        lines[2]["text"] = lines[2]["text"].rsplit(" ", 1)[0]               # a dropped word: side-A U lines
        lj = os.path.join(self.tmp.name, "placed.lines.json")
        with open(lj, "w") as fh:
            json.dump(doc, fh)
        wd = os.path.join(self.tmp.name, "placed")
        os.makedirs(wd)
        out = io.StringIO()
        judge.judge(self.pdf, 1, lj, wd, out=out, route=self.ROUTE)
        rows = [ln.split() for ln in out.getvalue().splitlines() if ln[:2] in ("G ", "U ")]
        k, tol = 400 / 200, 8                     # region px (200 dpi) -> 400 dpi; 2 pt of slack for quad boxes
        seen = collections.Counter()
        for r in rows:
            want = 18 if r[0] == "G" else 8               # G: the box, the place (2026-11-24), the kind (J4)
            self.assertEqual(len(r), want, r)
            x0, y0, x1, y1 = map(int, r[12:16] if r[0] == "G" else r[-4:])
            if r[0] == "G":
                self.assertLessEqual(abs(float(r[16])), judge.PLACE, r)
                self.assertIn(r[17], ("g", "s", "-"), r)
            g = lines[int(r[1][1:])]["region"]
            rx0, ry0 = g["top_left_x"] * k, g["top_left_y"] * k
            rx1, ry1 = rx0 + g["width"] * k, ry0 + g["height"] * k
            self.assertTrue(x0 < x1 and y0 < y1, r)
            self.assertTrue(rx0 - tol <= x0 and x1 <= rx1 + tol and ry0 - tol <= y0 and y1 <= ry1 + tol,
                            (r, (rx0, ry0, rx1, ry1)))
            seen[r[0] if r[0] == "G" else r[0] + r[2]] += 1
        self.assertGreater(seen["G"], 300)
        self.assertGreaterEqual(seen["UA"], 3, "the dropped word")
        self.assertGreaterEqual(seen["UB"], 1, "the invented word")

    def test_overlapping_boxes_pair_each_glyph_once(self):
        """a reading with a line boxed twice (overlapping regions) must not pair the page's glyphs twice"""
        clean, _ = self.run_judge(self.doc, "clean2")
        doc = copy.deepcopy(self.doc)
        doc["pages"][0]["lines"].insert(1, copy.deepcopy(doc["pages"][0]["lines"][0]))
        res, _ = self.run_judge(doc, "dup")
        self.assertLessEqual(res["glyphs"], res["a_glyphs"])
        self.assertLessEqual(res["glyphs"], clean["glyphs"])
        self.assertEqual(res["a_glyphs"], res["glyphs"] + res["a_unpaired"])

    def test_page_info_line_is_judged_as_text(self):
        """a running head typed page_info is the same ink as typed text (0864 p4, pdfdrill 68f2b43e: the IJCAI
        head typed page_info cost ours +0.022 when the judge dropped page_info leaves). Diagram lines stay out."""
        clean, _ = self.run_judge(self.doc, "as-text")
        doc = copy.deepcopy(self.doc)
        doc["pages"][0]["lines"][0].update(type="page_info", subtype="header")
        res, _ = self.run_judge(doc, "as-page-info")
        keys = ("lines", "glyphs", "a_unpaired", "b_unpaired", "flagged", "glyph", "a_glyphs")
        self.assertEqual({k: res[k] for k in keys}, {k: clean[k] for k in keys})
        self.assertEqual(res["a_unpaired"], 0)
        doc["pages"][0]["lines"][0]["type"] = "diagram"
        dia, _ = self.run_judge(doc, "as-diagram")
        self.assertEqual(dia["lines"], len(LINES) - 1)
        self.assertGreater(dia["a_unpaired"], 30)

    def test_page_info_line_without_region_stays_out(self):
        """a page_info line with text but region None (Gemma4 board18g, 1805.01788 p3 and lib:5a5c76391c9c p4:
        TypeError at 65f1cf4) is left out, as every line without a region was before; the rest is judged"""
        clean, _ = self.run_judge(self.doc, "with-all")
        doc = copy.deepcopy(self.doc)
        doc["pages"][0]["lines"].append({"type": "page_info", "text": "SIGIR '18, July 8-12", "region": None})
        res, _ = self.run_judge(doc, "noregion-page-info")
        keys = ("lines", "glyphs", "a_unpaired", "b_unpaired", "flagged", "glyph", "a_glyphs")
        self.assertEqual({k: res[k] for k in keys}, {k: clean[k] for k in keys})
        self.assertEqual(res["lines"], len(LINES))

    def test_unmeasurable_face_is_never_a_glyph_finding(self):
        """a paired glyph in a face TeX cannot set (judge.UNSETTABLE; board18 lib:c57ac038ae5f p293: 26 MathTime
        glyphs flagged against CMEX/CMSY/CMMI) is counted unmeasurable and is never a glyph finding; a page without
        such a face keeps every count. Here the page's own CMR is declared unsettable for one run."""
        _, res, _ = self.planted_run()
        self.assertEqual(res["unmeasurable"], 0)
        self.assertGreater(res["glyph"], 0)
        planted_doc = copy.deepcopy(self.doc)
        for i, ln in enumerate(planted_doc["pages"][0]["lines"]):
            for j in range(len(PLANTS)):
                old, new = PLANTS[(i + j) % len(PLANTS)]
                t = plant(ln["text"], old, new)
                if t:
                    ln["text"] = t
                    break
        keep = judge.UNSETTABLE
        judge.UNSETTABLE = re.compile(r"^CMR")
        try:
            um, rows = self.run_judge(planted_doc, "unsettable-cmr")
        finally:
            judge.UNSETTABLE = keep
        # the same character in the stand-in's design is never a glyph finding; a different character the page's
        # glyph name confirms is one, the ink being the stand-in's (twin_strict, 2026-12-02: planted e -> c in Myriad,
        # Optima, Times New Roman were counted as nothing)
        self.assertFalse([r for r in rows if r[2] == r[3] and r[-1] == "g"], "a pair of one character")
        if self.ROUTE == "glyph":                  # glyph names: the page's character is confirmed (twin_strict)
            self.assertEqual(um["glyph"], sum(1 for r in rows if r[2] != r[3] and r[-1] == "g"))
            self.assertGreaterEqual(um["glyph"], res["glyph"], "every planted letter, the thin ones too")
        else:                                      # the reference route reads no glyph names: as before
            self.assertEqual(um["glyph"], 0)
        self.assertEqual(um["unmeasurable"], um["glyphs"])
        for k in ("glyphs", "style", "a_unpaired", "b_unpaired"):
            self.assertEqual(um[k], res[k], k)

    def test_place_is_a_third(self):
        # planted sub <-> superscript moves read 0.33 to 0.46 (tools/plant_errors.py); A_{N,1} -> A^{N,1}: 0.366
        self.assertLess(judge.PLACE, 0.366)
        self.assertGreater(judge.PLACE, 0.30)

    def test_threshold_is_the_frozen_value(self):
        self.assertEqual(judge.THRESHOLD, 7)
        self.assertEqual(judge.UP, 8)



class JudgeDrawnArrow(unittest.TestCase):
    """an arrow the page draws as a path is the reading's arrow glyph of that direction at that place, once
    (arxiv.2002.06055 p42: numbers from its trace)"""
    T = ' transform=".1 0 0 -.1 0 792">'

    def page(self, x0=2926.0, x1=3060.49, tip=((3081.16, 6405.6), (3048.09, 6422.14), (3060.49, 6405.6),
                                               (3048.09, 6389.07)), y=6405.6):
        step = lambda k, p: '<%s x="%s" y="%s"/>' % (("moveto" if k == 0 else "lineto",) + tuple(p))
        return ('<stroke_path linewidth="4.4807"' + self.T + step(0, (x0, y)) + step(1, (x1, y)) + "</stroke_path>\n"
                + '<fill_path winding="nonzero"' + self.T + "".join(step(k, p) for k, p in enumerate(tip)) + "</fill_path>")

    def test_found_with_its_direction(self):
        ((way, tail, apex, y, kind),), other = judge.drawn_arrows(self.page())
        self.assertEqual((kind, other), ("", []))
        self.assertEqual((way, round(tail, 2), round(apex, 2), round(y, 2)), (1, 292.6, 308.12, 151.44))
        left = ((3282.06, 4182.55), (3315.13, 4166.02), (3302.73, 4182.55), (3315.13, 4199.09))
        ((way, tail, apex, y, kind),), _ = judge.drawn_arrows(self.page(3302.73, 3517.18, left, 4182.55))
        self.assertEqual((way, round(tail, 2), round(apex, 2)), (-1, 351.72, 328.21))

    def test_other_drawings_are_none(self):
        far = tuple((x + 60, y) for x, y in ((3081.16, 6405.6), (3048.09, 6422.14), (3060.49, 6405.6), (3048.09, 6389.07)))
        half = ((3081.16, 6405.6), (3048.09, 6422.14), (3060.49, 6405.6), (3048.09, 6400.0))
        square = ((3060.0, 6395.6), (3080.0, 6395.6), (3080.0, 6415.6), (3060.0, 6415.6))
        for tip in (far, half, square):
            arrows, other = judge.drawn_arrows(self.page(tip=tip))
            self.assertEqual((arrows, len(other)), ([], 2))             # and named as not compared
        back = ((2905.33, 6405.6), (2938.4, 6422.14), (2926.0, 6405.6), (2938.4, 6389.07))
        both = self.page() + self.page(tip=back).split("\n")[1]
        self.assertEqual([a[4] for a in judge.drawn_arrows(both)[0]], ["both"])           # a tip at both ends
        self.assertEqual(judge.drawn_arrows(self.page().split("\n")[0])[0], [])          # a bare line
        bar = self.page() + '<stroke_path' + self.T + '<moveto x="2926" y="6390"/><lineto x="2926" y="6421.2"/></stroke_path>'
        self.assertEqual([a[4] for a in judge.drawn_arrows(bar)[0]], ["bar"])           # a drawn \\mapsto
        dashed = self.page().replace('linewidth="4.4807"', 'linewidth="4.4807" dash_phase="0" dash="2.99 2.99"')
        self.assertEqual([a[4] for a in judge.drawn_arrows(dashed)[0]], ["dashed"])

    def test_a_stroked_tip(self):
        """tikz-cd's today: two curves through the tip's corner, the line ending 0.22 pt inside it"""
        page = ('<stroke_path transform="1 0 0 -1 108.041 10.618"><moveto x="3.5198" y="0"/><lineto x="18.58237" y="0"/>'
                '</stroke_path>\n<stroke_path transform="%s 126.84741 10.618"><moveto x="-2.32999" y="2.68843"/>'
                '<curveto x1="-1.9043" y1="1.07535" x2="-.9557" y2=".31364" x3="0" y3="0"/><curveto x1="-.9557" '
                'y1="-.31364" x2="-1.9043" y2="-1.07535" x3="-2.32999" y3="-2.68843"/></stroke_path>')
        ((way, _, apex, y, kind),), other = judge.drawn_arrows(page % "1 0 0 -1")
        self.assertEqual((way, round(apex, 3), y, kind, other), (1, 126.847, 10.618, "", []))
        self.assertEqual(judge.drawn_arrows(page % "-1 0 0 1")[0], [])          # pointing back into the line

    def test_both_drawn(self):
        pairs, _ = self.line()
        page, mine = self.ARROW[0], (1, 91.8, 106.5, 51.51, "")
        self.assertEqual(judge.drawn_alike(pairs, [page], [mine]), ([], []))
        self.assertEqual(judge.drawn_alike(pairs, [page], [mine, mine]), ([], [1]))        # one answers one
        self.assertEqual(judge.drawn_alike(pairs, [page], []), ([0], []))
        self.assertEqual(judge.drawn_alike(pairs, [], [mine]), ([], [0]))
        for other in ((-1, 106.5, 91.8, 51.51, ""), (1, 91.8, 106.5, 48.5, ""), (1, 91.8, 106.5, 51.51, "dashed")):
            self.assertEqual(judge.drawn_alike(pairs, [page], [other]), ([0], [0]))
        self.assertEqual(judge.on_drawn(*self.line(("&#x2192;", 91.2, 8.3)), [page[:4] + ("tail",)])[1:], (0, []))

    def test_what_is_not_compared_is_counted(self):
        S = judge.S
        region, bar = (0, 0, 100 * S, 100 * S), (10 * S, 20 * S - 1, 30 * S, 20 * S + 2)
        flat, upright, out = (10, 20, 30, 20), (40, 10, 40, 30), (140, 10, 140, 30)
        self.assertEqual(judge.uncompared([flat, upright, out], region, [bar]), 1)
        self.assertEqual(judge.uncompared([flat, upright, out], region, []), 2)
        frame = (-3, -3, -3, 103)                                        # a \\boxed frame's side, 3 pt outside
        self.assertEqual(judge.uncompared([frame, (-9, -3, -9, 103)], region, []), 1)

    def test_a_rule_drawn_as_an_image_is_counted(self):
        """arxiv.1511.08771 (dvips): every rule of the page is an image mask of one pixel"""
        mask = '<fill_image_mask transform=".48 0 -0 -24.48 249.228 96.712" colorspace="DeviceCMYK" color="0 0 0 1" width="1" height="1"/>'
        (x0, y0, x1, y1), = judge.drawn_arrows(mask)[1]
        self.assertEqual([round(v, 3) for v in (x0, y0, x1, y1)], [249.228, 72.232, 249.708, 96.712])
        white = '<fill_path colorspace="DeviceGray" color="1" transform="1 0 0 1 0 0"><moveto x="0" y="0"/><lineto x="9" y="9"/></fill_path>'
        self.assertEqual(judge.drawn_arrows(white), ([], []))

    def test_a_shaft_is_no_rule(self):
        x0, y, x1 = 292.6 * judge.S, round(152.19 * judge.S), 306.0 * judge.S
        row = lambda dy: ([(x, y + dy) for x in range(round(x0), round(x1))], 0)
        self.assertEqual(judge.not_shafts([row(0), row(12)], self.ARROW), [row(12)])

    @staticmethod
    def g(ch, x, w, y=154.68, top=7.0, low=2.0, size=9.96):
        return (ch, x, y, x, y - top, x + w, y + low, "F", size)

    def line(self, *between, dy=0.0):
        """page ": 1 [drawn] B (", reading the same with `between`; the reading's frame is shifted"""
        g = self.g
        a = [g("1", 283.44, 5.0), g("B", 312.12, 6.6), g("(", 318.72, 4.4)]
        b = [g("1", 83.4, 5.0, 54.0), g("B", 107.0, 6.6, 54.0), g("(", 113.6, 4.4, 54.0)]
        ub = [g(ch, x, w, 54.0 + dy, 4.2, -0.9) for ch, x, w in between]
        return list(zip(a, b)), ub

    ARROW = [(1, 292.6, 308.116, 152.19, "")]

    def test_takes_its_arrow_once(self):
        pairs, ub = self.line(("&#x2192;", 91.2, 8.3))
        self.assertEqual(judge.on_drawn(pairs, ub, self.ARROW), ([], 1, [0]))
        pairs, ub = self.line(("&#x2192;", 91.2, 4.0), ("&#x2192;", 98.0, 4.0))
        left, n, took = judge.on_drawn(pairs, ub, self.ARROW)
        self.assertEqual((len(left), n, took), (1, 1, [0]))

    def test_other_arrows_stay(self):
        for ch in ("&#x2190;", "&#x21d2;", "&#x21a6;", "&#x2212;", "&#xfffd;"):
            pairs, ub = self.line((ch, 91.2, 8.3))
            self.assertEqual(judge.on_drawn(pairs, ub, self.ARROW), (ub, 0, []))

    def test_another_place_stays(self):
        pairs, ub = self.line(("&#x2192;", 118.5, 8.3))                 # after the bracket
        self.assertEqual(judge.on_drawn(pairs, ub, self.ARROW), (ub, 0, []))
        pairs, ub = self.line(("&#x2192;", 91.2, 8.3), dy=-3.5)         # a third of its size higher
        self.assertEqual(judge.on_drawn(pairs, ub, self.ARROW), (ub, 0, []))

    def test_a_long_arrows_shaft_goes_with_it(self):
        for ch in ("&#x2212;", "&#xfffd;"):
            pairs, ub = self.line((ch, 88.0, 8.3), ("&#x2192;", 94.4, 8.3))
            if ch == "&#xfffd;":                                        # as flat as MnSymbol's
                ub[0] = ub[0][:4] + (50.9, ub[0][5], 51.36) + ub[0][7:]
            self.assertEqual(judge.on_drawn(pairs, ub, self.ARROW), ([], 2, [0]))
        pairs, ub = self.line(("&#x2212;", 88.0, 5.0), ("&#x2192;", 95.8, 8.3))     # a minus of its own
        self.assertEqual(judge.on_drawn(pairs, ub, self.ARROW), (ub[:1], 1, [0]))
        pairs, ub = self.line(("&#xfffd;", 88.0, 8.3), ("&#x2192;", 94.4, 8.3))     # nameless and not flat
        self.assertEqual(judge.on_drawn(pairs, ub, self.ARROW), (ub[:1], 1, [0]))


class JudgeStrokes(unittest.TestCase):
    """the drawn strokes of a formula, page against reading (CONTRACT "drawn strokes"): each difference once"""

    PAIRS = [(("x", 10.0 + 10 * k, 100.0, 10.0 + 10 * k, 95.0, 15.0 + 10 * k, 100.0, "CMMI10", 10.0),) * 2 for k in range(10)]

    @staticmethod
    def bar(x0, x1, y):
        return (float(x0), float(y), float(x1), float(y))

    @staticmethod
    def up(x, y0, y1):
        return (float(x), float(y0), float(x), float(y1))

    def frame(self, x0, y0, x1, y1):
        return [self.up(x0, y0, y1), self.up(x1, y0, y1), self.bar(x0, x1, y0), self.bar(x0, x1, y1)]

    def words(self, page, read, **k):
        return [w for w, _ in judge.stroke_findings(page, read, self.PAIRS, **k)]

    def test_a_bar_is_there_or_not(self):
        b = self.bar(10, 30, 90)
        self.assertEqual(self.words([b], [b]), [])
        self.assertEqual(self.words([b], []), ["missing"])
        self.assertEqual(self.words([], [b]), ["invented"])

    def test_pieces_are_one_bar(self):
        six = [self.up(50, 60 + 10 * k, 70 + 10 * k) for k in range(6)]
        self.assertEqual(self.words(six, [self.up(50, 60, 120)]), [])
        self.assertEqual(self.words(six[:2] + six[3:], [self.up(50, 60, 120)]), ["invented"])

    def test_an_upright_stands_at_its_place(self):
        self.assertEqual(self.words([self.up(52, 80, 110)], [self.up(53, 80, 110)]), [])
        self.assertIn("missing", self.words([self.up(52, 80, 110)], [self.up(55, 80, 110)]))

    def test_a_bar_both_comparisons_know_is_asked_for_its_length(self):
        known = lambda *bs: [(b[0], b[1] - 0.2, b[2], b[3] + 0.2) for b in bs]
        page, low, short = self.bar(10, 60, 90), self.bar(10, 60, 92), self.bar(10, 30, 90)
        self.assertEqual(self.words([page], [low], ruled=(known(page), known(low))), [])
        self.assertEqual(self.words([page], [low]), ["missing"])
        self.assertEqual(self.words([page], [short], ruled=(known(page), known(short))), ["missing"])

    def test_a_short_overline(self):                     # \overline over f for one over fg: 4 pt
        self.assertEqual(self.words([self.bar(10, 18.5, 90)], [self.bar(10, 14, 90)]), ["missing"])

    def test_what_is_told_already(self):
        page, big = self.bar(20, 40, 90), self.bar(14, 46, 86)
        self.assertEqual(self.words([page], [], on_ink=[(22.0, 89.0, 38.0, 91.0)]), [])          # \bar for \overline
        self.assertEqual(self.words([page], [], told=[(20.0, 89.5, 40.0, 90.5)]), [])
        glyph = [(25.0, 82.0, 30.0, 88.0)]
        self.assertEqual(self.words([page], [big], flagged=glyph), [])                          # \frac for \tfrac
        self.assertEqual(self.words([page], [], flagged=glyph), ["missing"])                    # no bar at all


    def test_where_the_glyphs_contradict_each_other_a_bar_has_no_place(self):  # held-out lib:a9647f8e368f p267 and two more
        def glyph(x, y, dx, dy=0.0):                      # (page glyph, reading glyph)
            return (("M", x + dx, y + dy, x + dx, y + dy - 5, x + dx + 8, y + dy, "F", 10.0), ("M", x, y, x, y - 5, x + 8, y, "F", 10.0))
        mixed = [glyph(20, 108, 0), glyph(31, 108, 18), glyph(20, 91, -15), glyph(31, 91, 30), glyph(80, 108, 5)]
        alike = [glyph(x, y, 40) for x, y in ((20, 108), (31, 108), (20, 91), (31, 91), (80, 108))]
        page, read = self.bar(150, 170, 100), self.bar(20, 39, 100)
        quads = lambda pairs, n: [a[3:7] for a, _ in pairs[:n]]
        find = lambda pairs, n, p=(), r=(): [w for w, _ in judge.stroke_findings(list(p), list(r), pairs, flagged=quads(pairs, 1), off=n)]
        self.assertEqual(find(mixed, 3, r=[read]), [])
        self.assertEqual(find(mixed, 2, r=[read]), ["invented"], "most of the line is right: the bar is judged")
        self.assertEqual([w for w, _ in judge.stroke_findings([], [read], mixed, off=5)], ["invented"], "no finding that counts")
        self.assertEqual(find(alike, 5, r=[read]), ["invented"], "another face: every glyph a finding, all in place")
        at = self.bar(20, 39, 100)                       # on the page, between glyphs that came from everywhere
        self.assertEqual(find(mixed, 3, p=[at]), [])
        self.assertEqual(find(mixed, 2, p=[at]), ["missing"])
        self.assertEqual(find(alike, 5, p=[page]), ["missing"])
        small = lambda d: [glyph(20, 108, 0), glyph(31, 108, d), glyph(20, 91, 0), glyph(31, 91, 0)]
        self.assertEqual(find(small(1.2), 4, r=[self.bar(20, 39, 100)]), ["invented"], "within the tolerance of a stroke")
        self.assertEqual(find(small(1.4), 4, r=[self.bar(20, 39, 100)]), [])
        self.assertEqual(find([glyph(20, 108, 0, d) for d in (0, 0, 0, 1.4)], 4, r=[self.bar(20, 39, 100)]), [], "up and down too")
        here = [glyph(x, y, 0) for x, y in ((20, 108), (31, 108), (20, 91), (31, 91))]
        self.assertEqual(find(here + [glyph(300, 108, 9), glyph(320, 108, -9)], 6, r=[read]), ["invented"], "the nearest 4 only")
        low = [glyph(x, y, 0, 400 - y + d) for (x, y), d in zip(((20, 808), (31, 808), (20, 791), (31, 791)), (0, 25, -9, 14))]
        self.assertTrue(judge.adrift(self.bar(20, 39, 400), 0, here + low, 8), "by height as well")
        self.assertTrue(judge.adrift(self.bar(20, 39, 400), 0, here + low, len(here + low) // 2 + 1))
        self.assertFalse(judge.adrift(self.bar(20, 39, 400), 0, here + low, len(here + low) // 2), "half is not more than half")
        # the same 4 glyphs in place, and 4 the page has at 200: near the bar on the side it is drawn on
        away = [glyph(x, y, 200 - x + d, 0) for (x, y), d in zip(((320, 108), (331, 108), (320, 91), (331, 91)), (0, 25, -9, 14))]
        self.assertTrue(judge.adrift(self.bar(200, 219, 100), 0, here + away, 8))
        self.assertFalse(judge.adrift(self.bar(200, 219, 100), 1, here + [glyph(x, y, 0) for x, y in ((190, 108), (201, 108), (190, 91), (201, 91))]
                                      + away, 8))

    def found(self, preamble, page, read):
        """the K lines of a one-line page read as `read`, and the kinds of its flagged G lines"""
        with tempfile.TemporaryDirectory(prefix="test-judge-strokes-") as d:
            res, out = _accent_case(d, "c", "We have $\\displaystyle " + page + "$ there.",
                                    "We have \\(\\displaystyle " + read + "\\) there.", preamble, route="glyph", typ="math")
        self.assertEqual((res["lines"], res["not_compiled"], res["a_unpaired"], res["b_unpaired"]), (1, 0, 0, 0), res)
        return [ln.split()[2] for ln in out if ln.startswith("K ")], \
            {ln.split()[-1] for ln in out if ln.startswith("G ") and ln.split()[8] == "1"}

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_a_glyph_that_does_not_count_excuses_no_bar(self):
        """a fraction bar 10 pt too long beside letters in a face TeX cannot set read exact (arxiv.2006.07859 p1)"""
        page = "E = \\frac{M+N+K}{r+s+t+u} + dxdy"
        long = "E = \\frac{M+N+K\\hspace{10pt}}{r+s+t+u\\hspace{10pt}}\\hspace{-10pt} + dxdy"
        bookman = ("\\usepackage{bookman}\\usepackage{mathptmx}\\renewcommand{\\rmdefault}{pbk}"
                   "\\DeclareSymbolFont{letters}{OT1}{pbk}{m}{it}\n")
        self.assertEqual(self.found(bookman, page, page), ([], {"-"}), "flagged, and none of them counts")
        self.assertEqual(self.found(bookman, page, long), (["invented"], {"-"}))
        # the known limit: Fourier's + are findings that count, and the bar beside them adds nothing
        self.assertEqual(self.found("\\usepackage{fourier}\n", page, long), ([], {"g", "s"}))

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_the_bar_between_columns_set_apart(self):
        """`adrift` on a page: every glyph differs, most without counting, and the reading sets the columns 12 mm apart"""
        text = "x = \\left(\\begin{array}{%s} MNK & rst\\\\ KMN & tsr\\end{array}\\right)"
        wide = "c@{\\hspace{6mm}}|@{\\hspace{6mm}}c"
        find = lambda spec: self.found("\\usepackage{fourier}\n", text % "c|c", text % spec)[0]
        self.assertEqual(find("c|c"), [])
        self.assertEqual(find("cc"), ["missing"] * 2, "the glyphs agree where the bar belongs: it is missing")
        self.assertNotIn("missing", find(wide), "no place to look for it")

    def test_the_bar_of_a_larger_root_is_one_finding_with_its_sign(self):    # arxiv.2107.03771 p9
        page, read = self.bar(20, 90, 87.4), self.bar(20, 90, 90)
        sign = lambda x1: [(12.6, 87, x1, 103)]           # its box ends where the bar starts, but for rounding
        for x1 in (20.0, 19.99):
            self.assertEqual(self.words([page], [read], flagged=sign(x1)), [])
        self.assertEqual(self.words([page], [read]), ["missing"], "a sign without a finding")
        self.assertEqual(self.words([page], [read], flagged=sign(19)), ["missing"], "a glyph beside it is not its sign")
        self.assertEqual(self.words([page], [], flagged=sign(19.99)), ["missing"], "no bar at all")

    def test_a_frame_is_one_object(self):
        f = self.frame(0, 80, 120, 110)
        self.assertEqual(self.words(f, f), [])
        self.assertEqual(self.words(f, self.frame(6, 80, 114, 110)), [])
        self.assertEqual(self.words(f, []), ["missing"])
        self.assertEqual(self.words([], f), ["invented"])
        self.assertEqual(self.words(f, f[1:]), ["missing"])
        self.assertEqual(self.words(f, self.frame(9, 80, 129, 110)), ["missing"])
        self.assertEqual(self.words(f, [], told=[(0.0, 79.0, 120.0, 81.0)]), [])

    def test_which_paths_are_strokes(self):
        line = lambda kind, *p: (kind, False, [tuple(map(float, q)) for q in p], False)
        bar, ground = line("white", (50, 50), (70, 50)), line("fill", (0, 0), (200, 0), (200, 200), (0, 200))
        self.assertEqual(judge.straight_strokes([bar]), [])
        self.assertEqual(judge.straight_strokes([ground, bar]), [(50.0, 50.0, 70.0, 50.0)])       # a slide, white on black
        self.assertEqual(judge.straight_strokes([line("stroke", (0, 50), (70, 50))], [20, 40, 70, 60]), [])   # a table's
        self.assertEqual(judge.straight_strokes([line("stroke", (50, 50), (70, 50))], None, [(1, 50, 72, 50, "")]), [])

    def test_a_short_one_counts_for_the_other_side(self):  # arxiv.2103.01507 p211: \\_ is 3.12 pt there, 2.99 set
        page, read = self.bar(20, 23.12, 100), self.bar(20, 22.99, 100)
        self.assertEqual(self.words([page], []), ["missing"])
        self.assertEqual(self.words([page], [], small=((), (read,))), [])
        self.assertEqual(self.words([], [page], small=((read,), ())), [])
        self.assertEqual(self.words([], [], small=((read,), (page,))), [], "neither is asked for")
        self.assertEqual(self.words([page], [], small=((), (self.bar(20, 22.99, 96),))), ["missing"], "elsewhere")
        line = ("stroke", False, [(20.0, 100.0), (22.99, 100.0)], False)
        self.assertEqual((judge.straight_strokes([line]), len(judge.straight_strokes([line], least=2.0))), ([], 1))

    def test_another_lines_stroke_is_on_the_page(self):  # held-out lib:4333fb33b38b p51: two lines over one formula
        b, f = self.bar(20, 40, 90), self.frame(0, 80, 120, 110)
        self.assertEqual(self.words([], [b], around=[b]), [])
        self.assertEqual(self.words([], [], around=[b]), [], "nor is it missing here")
        self.assertEqual(self.words([], [b], around=[self.bar(20, 40, 96)]), ["invented"])
        self.assertEqual(self.words([], f, around=f), [])
        self.assertEqual(self.words([], [b], around=[b], on_ink=[(22.0, 89.0, 38.0, 91.0)]), ["invented"], "an accent's ink")

    def test_an_arrows_head_is_the_arrows(self):          # sigma26-082 p22: a head in the middle of a line
        line = lambda *p: ("stroke", False, [tuple(map(float, q)) for q in p], False)
        arrow, head, far = (1, 50.0, 60.0, 100.0, ""), line((59, 98), (60, 100), (59, 102)), line((59, 108), (59, 112))
        self.assertEqual(judge.straight_strokes([head], None, [arrow]), [])
        self.assertEqual(len(judge.straight_strokes([head])), 1, "no arrow, a stroke")
        self.assertEqual(len(judge.straight_strokes([far], None, [arrow])), 1)
        self.assertEqual(len(judge.straight_strokes([line((59, 80), (59, 120))], None, [arrow])), 1, "a bar it runs into")
        self.assertEqual(judge.straight_strokes([line((50, 98), (50, 102))], None, [arrow]), [], "a bar at its tail")

    def test_a_stroke_is_one_lines(self):
        own, other = (0, 0, 1000, 100), (0, 120, 1000, 200)
        at = lambda y: self.bar(10, 60, y / judge.S)
        self.assertTrue(judge.stroke_line(at(50), own, [own, other]))
        self.assertTrue(judge.stroke_line(at(110), own, [own, other]))
        self.assertFalse(judge.stroke_line(at(150), own, [own, other]))

    def test_the_ends_of_a_stroke(self):
        page = [self.up(50, 60, 120)]                     # an arrow's shaft ends somewhere in its tip: 2.5 pt, then 2
        self.assertEqual(self.words(page, [self.up(50, 60, 116.5)]), [])
        self.assertEqual(self.words(page, [self.up(50, 60, 110)]), ["missing"])
        self.assertEqual(self.words([self.up(50, 90, 93.5)], []), ["missing"])                  # half of a short one

    def test_a_crossing_stroke_covers_nothing(self):
        self.assertEqual(self.words([(40.0, 90.0, 60.0, 110.0)], [(40.0, 110.0, 60.0, 90.0)]), ["missing", "invented"])
        self.assertGreater(judge.uncovered((50.0, 90.0, 50.0, 93.0), [(47.0, 91.5, 53.0, 91.5)]), 1)

    def test_where_a_rendered_stroke_stands(self):
        at = lambda x, y, dx, dy: (("x", x + dx, y + dy, x + dx, y - 5 + dy, x + 5 + dx, y + dy, "F", 10.0),
                                   ("x", x, y, x, y - 5, x + 5, y, "F", 10.0))
        pairs = [at(20, 100, 0, 3), at(30, 100, 0, 3), at(40, 100, 0, 3), at(52, 100, 4, 3)]
        places = judge.stroke_places(self.up(50, 90, 110), pairs)
        self.assertEqual({(p[0], p[1]) for p in places}, {(50.0, 93.0), (54.0, 93.0)}, "as the left and as the right one")
        pairs = [at(20, 100, 4, 3), at(52, 100, 0, 3), at(62, 100, 0, 3), at(72, 100, 0, 3)]
        self.assertIn(54.0, {p[0] for p in judge.stroke_places(self.up(50, 90, 110), pairs)})
        wide = [at(10, 100, 0, 0), at(20, 100, 3, 0), at(30, 100, 6, 0)]                        # a wider face on the page
        self.assertIn((10.0, 92.0, 41.0, 92.0), judge.stroke_places(self.bar(10, 35, 92), wide))

    def test_a_bar_between_two_rows(self):               # arxiv.2103.01507 p122: the rows of a display, shifted apart
        g = lambda x, y, dx: (("M", x + dx, y, x + dx, y - 5, x + 8 + dx, y, "F", 10.0), ("M", x, y, x, y - 5, x + 8, y, "F", 10.0))
        pairs = [g(20, 91, 50), g(31, 91, 50), g(20, 108.5, 0), g(31, 108.5, 0)]          # two of each row are nearest
        bar = self.bar(20, 29, 100)
        self.assertIn(bar, judge.stroke_places(bar, pairs), "an overline goes with the letter under it")
        self.assertIn((70.0, 100.0, 79.0, 100.0), judge.stroke_places(bar, pairs), "an underline with the one over it")
        self.assertEqual(judge.stroke_findings([bar], [bar], pairs), [])
        self.assertEqual([w for w, _ in judge.stroke_findings([self.bar(95, 104, 100)], [bar], pairs)], ["missing", "invented"])

    def test_the_glyph_at_the_bar_alone(self):           # the outermost ones at it are the other row's
        g = lambda x, y, dx: (("M", x + dx, y, x + dx, y - 5, x + 8 + dx, y, "F", 10.0), ("M", x, y, x, y - 5, x + 8, y, "F", 10.0))
        bar = self.bar(20, 29, 100)
        under = [g(17, 91, 50), g(25, 91, 50), g(20, 108.5, 0), g(31, 108.5, 0)]
        over = [g(17, 109, 50), g(25, 109, 50), g(20, 91.5, 0), g(31, 91.5, 0)]
        for pairs in (under, over):
            self.assertIn(bar, judge.stroke_places(bar, pairs))
        far = judge.stroke_places(bar, [*under, g(21, 114, -15)])
        self.assertIn(bar, far)
        self.assertNotIn((5.0, 100.0, 14.0, 100.0), far, "the nearest one only")

    def test_one_bar_covers_one_bar(self):               # coordinator 2026-12-13: two shifted rows, one overline missing
        g = lambda x, y, dx: (("M", x + dx, y, x + dx, y - 5, x + 8 + dx, y, "F", 10.0), ("M", x, y, x, y - 5, x + 8, y, "F", 10.0))
        pairs = [g(20, 91, 50), g(31, 91, 50), g(20, 108.5, 0), g(31, 108.5, 0)]
        own, next_, find = self.bar(20, 29, 100), self.bar(70, 79, 100), lambda p, r: judge.stroke_findings(p, r, pairs)
        self.assertEqual(find([own, next_], [own]), [("missing", next_)])
        self.assertEqual(find([next_, own], [own]), [("missing", next_)], "in either order")
        self.assertEqual([w for w, _ in find([next_], [own, self.bar(20, 29, 82)])], ["invented"])
        self.assertEqual(find([own], [own, own]), [], "drawn twice")

    def test_the_bars_are_matched_as_many_as_go(self):   # a takes its only place though b, asked first, could have it
        a, b, p, q = self.bar(0, 10, 50), self.bar(20, 30, 50), self.bar(40, 50, 50), self.bar(60, 70, 50)
        placed, _ = judge.settled([(a, [p, q]), (b, [p])], [p, q])
        self.assertEqual([x[1] for x in placed], [[q], [p]])

    def test_a_taken_bar_covers_no_other(self):
        a, below, beside, p = self.bar(0, 10, 50), self.bar(0, 10, 70), self.bar(10, 14, 50), self.bar(40, 50, 50)
        self.assertEqual(judge.settled([(a, [p]), (below, [p])], [p])[1], [[p], []])
        self.assertEqual(judge.settled([(a, [p]), (beside, [p])], [p])[1], [[p], [p]], "a rest of the same bar")

    def test_a_piece_stands_where_it_is_covered(self):
        long_, on, off = self.bar(0, 60, 50), self.bar(20, 30, 50), self.bar(20, 30, 80)
        for places in ([on, off], [off, on]):
            self.assertEqual(judge.settled([(on, places)], [long_])[0], [(on, [on])])

    def test_pieces_of_a_bar_need_no_partner(self):
        six, whole = [self.bar(10 + 10 * k, 20 + 10 * k, 90) for k in range(6)], self.bar(10, 70, 90)
        self.assertEqual(self.words(six, [whole]), [])
        self.assertEqual(self.words([whole], six), [])
        self.assertEqual(self.words([whole], six[:2] + six[3:]), ["missing"])
        self.assertEqual(self.words([self.bar(10, 67, 90)], [self.bar(10, 66, 90), self.bar(66, 70, 90)]), [], "a rest of one")

    def test_a_frame_moves_as_a_whole(self):
        moved = [(tuple([a[0], a[1] + 12, *a[2:]]), b) for a, b in self.PAIRS]
        page, read = self.frame(12, 80, 132, 110), self.frame(0, 80, 120, 110)
        self.assertEqual(judge.stroke_findings(page, read, moved), [])

    def test_which_strokes_a_path_has(self):
        path = lambda curved, *p: ("stroke", False, [tuple(map(float, q)) for q in p], curved)
        tri = path(False, (10, 10), (40, 10), (40, 40))
        self.assertEqual(len(judge.straight_strokes([tri])), 3)
        self.assertEqual(judge.straight_strokes([path(True, (10, 10), (30, 5), (40, 40))]), [(10.0, 10.0, 40.0, 40.0)])
        self.assertEqual(judge.straight_strokes([path(False, (10, 10), (12, 10))]), [])
        self.assertEqual(judge.straight_strokes([("fill", *tri[1:])]), [])

    def test_the_strokes_of_a_line(self):
        S, path = judge.S, lambda *p: ("stroke", False, [tuple(map(float, q)) for q in p], False)
        own, next_ = tuple(v * S for v in (10, 80, 60, 100)), tuple(v * S for v in (10, 70, 60, 95))
        bar = path((20, 90), (40, 90))
        got = lambda paths, boxes=(own,), others=(): judge.page_strokes(paths, own, list(boxes), [], list(others))
        self.assertEqual(got([bar]), [(20.0, 90.0, 40.0, 90.0)])
        self.assertEqual(got([bar], (own, next_)), [(20.0, 90.0, 40.0, 90.0)], "in two boxes: its own line asks for it")
        self.assertEqual(got([bar], others=[(20, 89.8, 40, 90.2)]), [], "a rule the raster comparison gave another line")
        frame = lambda x0, y0, x1, y1: path((x0, y0), (x1, y0), (x1, y1), (x0, y1))
        self.assertEqual(len(got([frame(3, 73, 67, 107)])), 4, "7 pt round the formula")
        self.assertEqual(got([frame(3, 73, 30, 107)]), [], "not round it")

    def test_strokes_a_holds_what_no_other_count_holds(self):
        f, b = self.frame(0, 80, 120, 110), self.bar(20, 40, 90)
        self.assertEqual(judge.strokes_asked(f + [b, self.up(60, 85, 105)]), 3, "a frame is one")
        self.assertEqual(judge.strokes_asked([b], [(20.0, 89.8, 40.0, 90.2)]), 0, "in rules_a already")
        self.assertEqual(judge.strokes_asked([b], (), [(22.0, 89.0, 38.0, 91.0)]), 0, "an accent's ink")
        self.assertEqual(len(self.words(f + [b], [])), judge.strokes_asked(f + [b]), "above the line as below it")

    def test_strokes_count_on_both_sides_of_the_line(self):
        c = dict(glyphs=2, rules_a=1, strokes_a=1, strokes_missing=1)
        self.assertEqual(rects.residual(c, "OK"), ("OK", "0.2500"))
        self.assertEqual(rects.residual(dict(c, strokes_missing=0, strokes_invented=2), "OK"), ("OK", "0.5000"))
        self.assertEqual(rects.residual(dict(c, strokes_missing=0), "OK"), ("OK", "0.0000"))

    def test_what_a_clip_cuts_off_is_not_drawn(self):
        box = lambda x0, y0, x1, y1: (f'<moveto x="{x0}" y="{y0}"/><lineto x="{x1}" y="{y0}"/><lineto x="{x1}" y="{y1}"/>'
                                      f'<lineto x="{x0}" y="{y1}"/><closepath/>')
        path = lambda *b: f'<fill_path winding="nonzero" colorspace="DeviceGray" color="0" transform="1 0 0 1 0 0">{box(*b)}</fill_path>'
        text = (f'<clip_path winding="nonzero" transform="1 0 0 1 0 0">{box(0, 0, 50, 50)}</clip_path>'
                + path(10, 10, 20, 11) + path(80, 10, 90, 11) + "<pop_clip/>" + path(80, 30, 90, 31))
        left = [p[2][0] for p in judge.drawn_paths(judge.visible(text))]
        self.assertEqual(left, [(10.0, 10.0), (80.0, 30.0)])


if __name__ == "__main__":
    unittest.main()


UNI = [
    "The temperature fell to $-5$ degrees and rose to $-2$ again,",
    "while this line has a macro no package defines: \\nosuchmacro here,",
    "and this last line reads 70% of the plain text as written.",
]


@unittest.skipUnless(all(map(shutil.which, ("pdflatex", "mutool"))), "needs pdflatex and mutool")
class OtfMathsScriptDesigns(unittest.TestCase):
    """an OpenType Latin Modern page's script digits are its 7 pt design, its script punctuation the 10 pt scaled
    (`otf_designs`; outside Chats-5 p7: \\sum_{k=1}'s = drawn in LMRoman7, glyph findings in every column)"""

    def test_script_equals_is_the_10_and_script_digit_the_7(self):
        pre = "\\DeclareMathSizes{13.19}{13.19}{9.23}{6.6}" + judge.otf_designs(13.19, 9.23, 6.6)
        with tempfile.TemporaryDirectory(prefix="test-judge-otf-") as d:
            pdf, err, dropped = judge.compile_lines(["$x_{k=1} + (y)$"], [13.19], pre, d)
            self.assertEqual((err, dropped), ({}, set()))
            tr = subprocess.run(["mutool", "trace", pdf], capture_output=True, text=True).stdout
        drawn, font = {}, None
        for ln in tr.splitlines():
            m = re.search(r'font="[A-Z]{6}\+([^"]+)".*?trm="([\d.]+)', ln)
            if m:
                font = (m[1], round(float(m[2]), 1))
            m = re.search(r'<g unicode="([^"]+)"', ln)
            if m and font:
                drawn.setdefault(m[1], set()).add(font)
        self.assertIn(("LMRoman10-Regular", 9.2), drawn["="], "the script =")
        self.assertIn(("LMRoman7-Regular", 9.2), drawn["1"], "the script digit")
        self.assertIn(("LMRoman10-Regular", 13.2), drawn["+"], "the text-style +")


@unittest.skipUnless(all(map(shutil.which, ("pdflatex", "mutool"))), "needs pdflatex and mutool")
class UpgreekForms(unittest.TestCase):
    """a reading's upgreek forms set (coordinator 323dfc80): in Euler Roman at the line's sizes, and beside
    newtxmath, which has its own \\upalpha"""

    def fonts(self, pre):
        with tempfile.TemporaryDirectory(prefix="test-judge-upgreek-") as d:
            pdf, err, dropped = judge.compile_lines(["$\\upeta_{\\uptheta} + \\Upgamma \\upvarphi$"], [10.0], pre, d)
            self.assertEqual((err, dropped), ({}, set()))
            info = subprocess.run(["mutool", "info", "-F", pdf], capture_output=True, text=True).stdout
            return {line.split('"')[1].split("+")[-1] for line in info.splitlines() if '"' in line}

    def test_set_in_euler_with_its_script_size(self):
        self.assertTrue({"EURM10", "EURM7"} <= self.fonts(""))

    def test_newtxmath_keeps_its_own(self):
        self.assertIn("LibertineMathMI", self.fonts("\\usepackage[libertine]{newtxmath}"))

    def test_an_error_stays_on_its_line(self):
        """the definitions add no preamble line: the error of the second line is the second line's (a line more moved
        every error to the next line: 35 columns of the 181-set gate)"""
        with tempfile.TemporaryDirectory(prefix="test-judge-upgreek-") as d:
            pdf, err, dropped = judge.compile_lines(["$\\upeta$", "$\\inknosuchmacro$", "$x$"], [10.0] * 3, "", d)
        self.assertEqual(set(err), {1})

    def test_every_form(self):
        self.assertEqual(len(judge.UPGREEK_CODES), 38)
        for name in ("upeta", "upvarphi", "Upgamma", "Upomega", "upvarrho", "upvarsigma"):
            self.assertIn("\\providecommand\\%s{" % name, judge.UPGREEK)


@unittest.skipUnless(all(map(shutil.which, ("pdflatex", "mutool"))), "needs pdflatex and mutool")
class JudgeArrowKinds(unittest.TestCase):
    """a drawn \\Rightarrow and \\twoheadrightarrow were plain arrows to drawn_arrows (held-out lib:45f88c7592a6 p159): a
    reading's plain arrow for one read exact"""
    WANT = (("r", ""), ("r,Rightarrow", "double"), ("r,two heads", "heads"), ("r,hook", "hook"), ("r,hook'", "hook'"),
            ("r,mapsto", "bar"), ("r,tail", "tail"), ("r,leftrightarrow", "both"), ("r,dashed", "dashed"),
            ("r,dashed,hook", "dashed+hook"), ("r,tail,two heads", "heads+tail"))

    def test_kinds_of_tikz_cd(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-kinds-") as d:
            with open(os.path.join(d, "k.tex"), "w", encoding="utf-8") as fh:
                fh.write("\\documentclass{article}\\usepackage{tikz-cd}\\pagestyle{empty}\\begin{document}\n%s\n"
                         "\\end{document}\n" % "\n\n".join("\\begin{tikzcd}A\\ar[%s]&B\\end{tikzcd}" % o for o, _ in self.WANT))
            run = subprocess.run(["pdflatex", "-interaction=batchmode", "k.tex"], cwd=d, capture_output=True)
            if run.returncode:
                self.skipTest("needs tikz-cd")
            arrows, other = judge.drawn_arrows(judge.trace_text(os.path.join(d, "k.pdf"), 1, 1))
        self.assertEqual([(a[0], a[4]) for a in sorted(arrows, key=lambda a: a[3])], [(1, k) for _, k in self.WANT])
        self.assertEqual(len(other), 2)          # the two tails, which are not told from other ones; no white line

    def test_only_a_white_line_drawn_after_makes_two(self):
        """tikz-cd's `crossing over` draws its white line first"""
        line = ('<stroke_path linewidth="%s" colorspace="DeviceGray" color="%d" transform="1 0 0 1 0 0"><moveto x="10" '
                'y="50"/><lineto x="%d" y="50"/></stroke_path>\n')
        tip = ('<stroke_path linewidth=".4" colorspace="DeviceGray" color="0" transform="1 0 0 1 0 0"><moveto x="28" y="48"/>'
               '<lineto x="31" y="50"/><lineto x="28" y="52"/></stroke_path>\n')
        black = line % ("2.3", 0, 30)
        kinds = lambda t: [a[4] for a in judge.drawn_arrows(t)[0]]
        self.assertEqual(kinds(black + line % ("1.5", 1, 30) + tip), ["double"])
        self.assertEqual(kinds(line % ("1.5", 1, 30) + black + tip), [""])
        self.assertEqual(kinds(black + line % ("1.5", 1, 20) + tip), [""])     # another white line
        self.assertEqual(kinds(black + tip + tip.replace("stroke", "fill")), [""])   # one tip, stroked and filled

    def test_a_glyph_answers_its_own_kind(self):
        F = "CMMI10"
        a = ("A", 10.0, 50.0, 10.0, 43.0, 17.0, 50.0, F, 10.0)
        b = ("B", 50.0, 50.0, 50.0, 43.0, 57.0, 50.0, F, 10.0)
        page = lambda kind: [(1, 20.0, 47.0, 47.5, kind)]
        glyph = lambda c: (c, 20.0, 50.0, 20.0, 44.0, 47.0, 51.0, "CMSY10", 10.0)
        for c, kind in (("&#x2192;", ""), ("&#x21d2;", "double"), ("&#x27f9;", "double"), ("&#x21a0;", "heads")):
            for k in ("", "double", "heads", "hook", "bar", "both"):
                want = ([], 1, [0]) if k == kind else ([glyph(c)], 0, [])
                self.assertEqual(judge.on_drawn([(a, a), (b, b)], [glyph(c)], page(k)), want, (c, k))
        eq = ("=", 18.0, 50.0, 18.0, 44.0, 26.0, 51.0, "CMR10", 10.0)             # \\Longrightarrow: = and \\Rightarrow
        long = ("&#x21d2;", 24.0, 50.0, 24.0, 44.0, 47.0, 51.0, "CMSY10", 10.0)
        self.assertEqual(judge.on_drawn([(a, a), (b, b)], [eq, long], page("double")), ([], 2, [0]))
        self.assertEqual(judge.on_drawn([(a, a), (b, b)], [eq, glyph("&#x2192;")], page(""))[0], [eq])


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class JudgeLinesThatDoNotCompile(unittest.TestCase):
    """A reading's U+2212 is set as $-$ and pairs; a line pdflatex cannot set is NOT_COMPILED and the other lines
    still typeset and pair (board pages 0864 p4 and lib:88d76967110e p170 had lost every line to one)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-uni-")
        d = cls.tmp.name
        src = [UNI[0], "while this line has a macro no package defines: here,", UNI[2].replace("%", "\\%")]
        with open(os.path.join(d, "page.tex"), "w") as fh:
            fh.write("\\documentclass[10pt]{article}\n\\usepackage[margin=2.5cm]{geometry}\n\\pagestyle{empty}\n"
                     "\\begin{document}\n\\noindent\\raggedright\n" + "\\\\\n".join(src) + "\n\\end{document}\n")
        subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                       capture_output=True, check=True)
        cls.pdf = os.path.join(d, "page.pdf")
        x = subprocess.run(["pdftotext", "-bbox-layout", cls.pdf, "-"], capture_output=True, text=True,
                           check=True).stdout
        boxes = [tuple(float(v) for v in m) for m in WORD.findall(x)]
        assert len(boxes) == 3, boxes
        wpt, hpt = judge.page_size(cls.pdf, 1)
        k = 200 / 72
        # the reading as a text-layer reader writes it: the real U+2212, a raw %, and one line that cannot compile
        texts = ["The temperature fell to \u22125 degrees and rose to \u22122 again,", UNI[1], UNI[2]]
        doc = {"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k), "lines": [
            {"type": "text", "text": t, "region": {"top_left_x": int(b[0] * k) - 2, "top_left_y": int(b[1] * k) - 2,
                                                  "width": int((b[2] - b[0]) * k) + 4,
                                                  "height": int((b[3] - b[1]) * k) + 4}}
            for t, b in zip(texts, boxes)]}]}
        cls.doc = doc
        lj = os.path.join(d, "r.lines.json")
        with open(lj, "w") as fh:
            json.dump(doc, fh)
        out = io.StringIO()
        os.makedirs(os.path.join(d, "w"))
        cls.res = judge.judge(cls.pdf, 1, lj, os.path.join(d, "w"), out=out)
        cls.out = out.getvalue().splitlines()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_minus_pairs(self):
        minus = [ln.split() for ln in self.out if ln.startswith("G L0 &#x2212; ")]   # mutool writes the entity
        self.assertEqual(len(minus), 2, "both U+2212 glyphs pair")
        self.assertTrue(all(r[8] == "0" for r in minus), minus)

    def test_broken_line_is_reported_and_the_others_pair(self):
        self.assertEqual([ln for ln in self.out if ln.startswith("N ")][:1][0].split()[:3], ["N", "L1", "NOT_COMPILED"])
        self.assertEqual(self.res["not_compiled"], 1)
        paired = {ln.split()[1] for ln in self.out if ln.startswith("G ")}
        self.assertEqual(paired, {"L0", "L2"}, "lines 0 and 2 typeset and pair")
        self.assertEqual(self.res["flagged"], 0)
        self.assertIn("STATUS OK", self.out)

    def test_broken_line_carries_its_region_box(self):
        """an N line ends in its line's region box in the G/U/R frame (the page at 400 dpi), so board_run places it
        by position, not by L-number"""
        n = [ln.split() for ln in self.out if ln.startswith("N ")][0]
        g = self.doc["pages"][0]["lines"][1]["region"]
        k = 400 / 200
        want = [math.floor(g["top_left_x"] * k), math.floor(g["top_left_y"] * k),
                math.ceil((g["top_left_x"] + g["width"]) * k), math.ceil((g["top_left_y"] + g["height"]) * k)]
        self.assertEqual([int(v) for v in n[-4:]], want, n)

    def test_unpaired_ink_is_counted(self):
        """the board's ink residual needs every original glyph that paired with nothing: the broken line's own"""
        r = self.res
        self.assertEqual(r["a_glyphs"], r["glyphs"] + r["a_unpaired"])
        line1 = len("whilethislinehasamacronopackagedefines:here,")        # its glyphs on the page, no spaces
        self.assertGreaterEqual(r["a_unpaired"], line1)
        self.assertGreaterEqual(r["b_unpaired"], 0)

    def test_latex_text(self):
        self.assertEqual(judge.latex_text("70% of"), "70\\% of")
        self.assertEqual(judge.latex_text("5\\% stays"), "5\\% stays")
        self.assertEqual(judge.latex_text("\u22121 and $a\u2212b$"), "$-$1 and $a- b$")
        self.assertEqual(judge.latex_text("\ufb01nd \uff05"), "find \\%")
        self.assertEqual(judge.latex_text("\u03b1"), "$\\alpha$")

    def test_style_of_libertine_names(self):
        self.assertEqual(judge.style("ABCDEF+LinLibertineTI"), "i")
        self.assertEqual(judge.style("ABCDEF+LinLibertineTB"), "b")
        self.assertEqual(judge.style("ABCDEF+LinLibertineT"), "")
        self.assertEqual(judge.style("ABCDEF+LibertineMathMI"), "xi")
        self.assertEqual(judge.style("LibertineMathRM"), "x")

    def test_style_of_libertines_older_maths_italic(self):
        """an older newtxmath[libertine] draws maths letters in LinLibertineI (5, 7) beside its text italic
        LinLibertineTI (eqlists arxiv.2006.07859 p1: M and alpha in LinLibertineI7 were "maths_text")"""
        for n in ("LinLibertineI", "ABCDEF+LinLibertineI7", "LinLibertineI5"):
            self.assertEqual(judge.style(n), "xi", n)
        for n, want in (("LinLibertineTI", "i"), ("LinLibertineOI", "i"), ("LinLibertineT", ""), ("LinLibertineTB", "b"),
                        ("LinLibertineTBI", "bi")):
            self.assertEqual(judge.style(n), want, n)

    def test_style_of_adobes_short_bold(self):
        """Bd is bold (held-out lib:23273a9ca353 p1's AdvCaeciliaBdIt read italic only, board lib:44e3840fd17e p378's
        HelveticaNeueLTStd-BdCn plain); by its capital B, so a lowercase hash ending in bd is none"""
        self.assertEqual(judge.style("ABCDEF+AdvCaeciliaBdIt"), "bi")
        self.assertEqual(judge.style("AdvCaeciliaBd"), "b")
        self.assertEqual(judge.style("HelveticaNeueLTStd-BdCn"), "b")
        self.assertEqual(judge.style("AdvCaeciliaIt"), "i")
        self.assertEqual(judge.style("AdvTT12abd"), "", "a hash")
        self.assertEqual(judge.style("Bdoni-Roman"), "", "Bd inside a word")
        self.assertEqual(judge.style("FrutigerLTStd-BdCn"), "b")
        self.assertEqual(judge.style("AdvTT7ba55b3c.B"), "b")

    def test_style_of_a_numbered_demi(self):
        """held-out lib:24ebb7777b90 p263: URWGothicL-Demi3's "mi3" is no maths italic (cmmi10's mi10 still is)"""
        self.assertEqual(judge.style("ABCDEF+URWGothicL-Demi3"), "b")
        self.assertEqual(judge.style("URWGothicL-DemiObli3"), "bi")
        self.assertEqual(judge.style("ABCDEF+CMMI10"), "xi")

    def test_style_of_latin_modern_maths(self):
        """lmodern's maths fonts are maths like CMMI's: held-out Uebung12 p2, the page's CMMI10 p n k against the
        snippet's LMMathItalic10 read xi against i, a style finding from the names alone"""
        self.assertEqual(judge.style("ABCDEF+LMMathItalic10-Regular"), "xi")
        self.assertEqual(judge.style("LMMathSymbols7-Regular"), "x")
        self.assertEqual(judge.style("LMMathExtension10-Regular"), "x")
        self.assertEqual(judge.style("LMRoman10-Regular"), "")


def _accent_case(tmp, name, page_line, read_line, preamble="", route="render", typ="text", setter=True, extra_pre="",
                 size="10pt"):
    """one-line page set by pdflatex, read back as `read_line`; returns (res, judge output lines)"""
    d = os.path.join(tmp, name)
    os.makedirs(d)
    with open(os.path.join(d, "page.tex"), "w") as fh:
        fh.write("\\documentclass[" + size + "]{article}\n\\usepackage[margin=2.5cm]{geometry}\n" + preamble +
                 "\\pagestyle{empty}\n\\begin{document}\n\\noindent " + page_line + "\n\\end{document}\n")
    run = subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                         capture_output=True)
    if run.returncode:                                   # the fixture's own failure, with its cause (once under load,
        log = os.path.join(d, "page.log")                # 2026-12-25: JudgeSmallCapsByGlyphName's libertine page)
        tail = open(log, encoding="latin-1").read()[-1500:] if os.path.exists(log) else run.stdout.decode("latin-1")[-1500:]
        raise AssertionError("pdflatex exit %d on the fixture page:\n%s\nstderr: %s"
                             % (run.returncode, tail, run.stderr.decode("latin-1")[-500:]))
    pdf = os.path.join(d, "page.pdf")
    x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout
    bs = [tuple(float(v) for v in m) for m in WORD.findall(x)]          # pdftotext splits tall maths into "lines":
    b = (min(v[0] for v in bs), min(v[1] for v in bs), max(v[2] for v in bs), max(v[3] for v in bs))   # one line
    wpt, hpt = judge.page_size(pdf, 1)
    k = 200 / 72
    doc = {"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k), "lines": [
        {"type": typ, "text": read_line, "region": {"top_left_x": int(b[0] * k) - 2, "top_left_y": int(b[1] * k) - 2,
                                                      "width": int((b[2] - b[0]) * k) + 4,
                                                      "height": int((b[3] - b[1]) * k) + 4}}]}]}
    lj = os.path.join(d, "r.lines.json")
    with open(lj, "w") as fh:
        json.dump(doc, fh)
    out = io.StringIO()
    os.makedirs(os.path.join(d, "w"))
    res = judge.judge(pdf, 1, lj, os.path.join(d, "w"), out=out, route=route, setter=setter,   # route: b123
                      extra_pre=extra_pre)
    return res, out.getvalue().splitlines()


#: maths symbols a text-layer reading writes as Unicode that pdflatex (utf8) cannot set: the judge dropped them and the
#: page's glyphs stayed unpaired in every reading (board 1511.08771 p2709: U+2283, U+2295, U+2032; U+2217, U+2261,
#: U+2200 on other board pages, 2026-11-18)
MATH_SYMBOLS = {"⊃": "\\supset", "⊕": "\\oplus", "≡": "\\equiv", "∀": "\\forall", "∗": "\\ast"}


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class JudgeMathSymbols(unittest.TestCase):
    """⊃ ⊕ ≡ ∀ ∗ ′ in a reading are set and pair with the page's glyphs, in text and in maths; none is dropped."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-sym-")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    PAGE = ("The chain $su_7\\supset so_7$ with $(1)\\oplus(2)$, $a\\equiv b$ for $\\forall x$, $a\\ast b$ and $f'$ "
            "holds.")

    def check(self, name, read_line):
        res, out = _accent_case(self.tmp.name, name, self.PAGE, read_line)
        self.assertEqual([ln for ln in out if ln.startswith("D U+")], [], "no character is dropped")
        self.assertEqual(res["unmappable"], 0)
        for ch in list(MATH_SYMBOLS) + ["′"]:
            ent = "&#x%04x;" % ord(ch)
            hit = [ln for ln in out if ln.startswith("G L0 ") and ln.split()[2].lower() in (ch, ent)]
            self.assertTrue(hit, f"U+{ord(ch):04X} on the page pairs")

    def test_text_mode(self):          # as a text-layer reader writes the line
        self.check("text", "The chain su7⊃so7 with (1)⊕(2), a≡b for ∀x, a∗b and f′ holds.")

    def test_maths_mode(self):         # as the three-page reading of 1511.08771 p2709 wraps it
        self.check("maths", "The chain $su_7⊃so_7$ with $(1)⊕(2)$, $a≡b$ for $∀x$, $a∗b$ "
                            "and $f′$ holds.")

    def test_latex_text(self):
        for ch, cmd in MATH_SYMBOLS.items():
            self.assertEqual(judge.latex_text("a" + ch + "b"), "a$" + cmd + "$b")
            self.assertEqual(judge.latex_text("$a" + ch + "b$"), "$a" + cmd + " b$")
        self.assertEqual(judge.latex_text("f′"), "f$'$")
        self.assertEqual(judge.latex_text("$f′$"), "$f' $")


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))

class JudgeLevelRow(unittest.TestCase):
    """the row a top-level bar goes with (eqlists 2026-12-13: arxiv.2004.05631v1 p89, "= 1/4 [2 1; 1 2]"). The heights
    are the rendering's: baselines 14.2, -19.6 and 46.8 px under the bar, the brackets' origins 63.9 over it"""

    @staticmethod
    def row(text, under, size=10.0, font="CMR10"):
        g = lambda t: (t, 0.0, (500 + under) / judge.S, 0.0, 0.0, 5.0, 5.0, font, size)
        return [(g(t), g(t)) for t in text]

    def test_a_fraction_bar_goes_with_its_axis(self):
        eq, fences = self.row("=", 14.2), self.row("[]", -63.9, font="CMEX10")
        self.assertIs(judge.level_row([fences, eq, self.row("21", -19.6), self.row("12", 46.8)], 500)[0], eq[0])

    def test_without_one_the_commonest_row(self):
        a, b = self.row("abc", 40), self.row("xy", 22, 7.0)
        self.assertEqual(judge.level_row([b, a], 500), a)
        fences = self.row("[]()", -63.9, font="CMEX10")
        self.assertEqual(judge.level_row([fences, a], 500), a, "fences are no row")
        self.assertEqual(judge.level_row([fences], 500), fences, "unless there is nothing else")

    def test_the_longest_of_two_on_the_axis(self):
        one, two = self.row("=", 14), self.row("a+b", 13)
        self.assertEqual(judge.level_row([one, two], 500), two)

    def test_the_axis_is_of_the_rows_own_size(self):
        small = self.row("=", 8.3, 6.0)
        self.assertEqual(judge.level_row([self.row("ab", 40, 6.0), small], 500), small)

    def test_a_script_is_no_baseline(self):              # held-out fncom p3: its * stood 8.3 px under the bar
        line = self.row("x=-1x", 32.2, 9.0)
        self.assertEqual(judge.level_row([self.row("*", 8.3, 6.0), line], 500), line)

    def test_fences_count_in_a_row_with_others(self):    # held-out lib:a5bfafbb1e44 p8: 3 letters and 4 fences
        line, scripts = self.row("(\u03b8)=(\u03b8)", 29.9, 8.2), self.row("sosi", 35.6, 5.8)
        self.assertEqual(judge.level_row([scripts, line], 500), line)


class JudgeMarkOwners(unittest.TestCase):
    """a mark belongs to the line its base belongs to, also where no line judged holds the base (eqlists 2026-12-13:
    t-498aaef25ecbb8d5, a right reading 0.0323 from 9bb11e3 on)"""
    BOX = (100, 300, 900, 380)

    @staticmethod
    def g(t, x, base, w=20, up=26, down=8, size=9.96, font="CMMI10", at=None):
        """a glyph in px of the 400 grid: text, left edge, baseline, width, its quad's reach over and under it"""
        S = judge.S
        return (t, (x if at is None else at) / S, base / S, x / S, (base - up) / S, (x + w) / S, (base + down) / S, font, size)

    def own(self, *cs, boxes=None):
        o = judge.line_owners(list(cs), [self.BOX] if boxes is None else boxes, 1.6)
        return [o.get(k) for k in range(len(cs))]

    def test_a_stroke_of_the_line_above(self):
        # arxiv.2409.02789v2 p3: "For i \\neq j" ends 30 px over the display, whose C stands under the stroke
        stroke = self.g("&#x338;", 400, 280, w=1, up=40, down=12, font="CMSY10")
        sign, under = self.g("=", 400, 280, w=40, font="CMR10"), self.g("C", 395, 352, w=36, up=38)
        self.assertEqual(self.own(stroke, sign, under), [None, None, 0])
        # without its sign it is still no accent of the C
        self.assertEqual(self.own(stroke, under), [None, 0])
        # the line above judged too: the stroke is that line's
        self.assertEqual(self.own(stroke, sign, under, boxes=[self.BOX, (100, 240, 900, 292)]), [1, 1, 0])

    def test_a_stroke_of_the_line_below(self):
        # its centre in the box, the sign it strikes outside
        stroke = self.g("&#x338;", 400, 400, w=1, up=60, down=0, font="CMSY10")
        sign = self.g("=", 401, 400, w=40, up=14, down=0, font="CMR10")
        self.assertEqual(self.own(stroke, sign), [None, None])

    def test_a_stroke_with_no_sign_beside_it_stays(self):
        stroke = self.g("&#x338;", 890, 350, w=1, up=40, down=12, font="CMSY10")
        far = self.g("=", 960, 350, w=40, font="CMR10")
        self.assertEqual(self.own(stroke, far), [0, None])

    def test_a_stroke_that_sticks_out(self):
        # the sign's centre in the box, the stroke's 8 px over it
        stroke = self.g("&#x338;", 400, 330, w=1, up=76, down=0, font="CMSY10")
        sign = self.g("=", 402, 330, w=40, up=14, down=0, font="CMR10")
        self.assertEqual(self.own(stroke, sign), [0, 0])
        # the sign right of it, not the letter before, which another line holds
        before = self.g("i", 378, 330, w=20)
        self.assertEqual(self.own(before, stroke, sign, boxes=[(100, 300, 398, 380), (400, 300, 900, 380)]), [0, 1, 1])

    def test_a_stroke_goes_with_its_sign_and_with_no_other(self):
        # the box ends over the baseline: the stroke hangs below it with its centre and its origin, the sign does not
        stroke = self.g("&#x338;", 400, 384, w=1, up=0, down=30, font="CMSY10")
        self.assertEqual(self.own(stroke, self.g("=", 402, 384, w=40, up=30, down=0)), [0, 0])
        # its centre in one line's box and its sign in the next one's
        stroke = self.g("&#x338;", 400, 350, w=1, up=40, down=12, font="CMSY10")
        self.assertEqual(self.own(stroke, self.g("=", 402, 350, w=40), boxes=[(100, 300, 402, 380), (402, 300, 900, 380)]),
                         [1, 1])
        # a narrow sign, and the letter after it outside the box
        bar, a = self.g("|", 402, 350, w=10), self.g("a", 416, 350)
        self.assertEqual(self.own(stroke, a, bar, boxes=[(100, 300, 412, 380)]), [0, None, 0])

    def test_an_accent_of_the_line_above(self):
        # \\hat{x} in the text line, its x between the accent and the display's M: the accent is not M's
        hat, x = self.g("&#x302;", 400, 288, w=24, up=38, down=-20), self.g("x", 402, 288, up=18, down=0)
        M = self.g("M", 395, 352, w=44, up=52, down=0)
        self.assertEqual(self.own(hat, x, M), [None, None, 0])
        # \\hat{M} in the display, the accent over the box: M's, as before
        hat = self.g("&#x302;", 405, 324, w=24, up=40, down=-28)
        self.assertEqual(self.own(hat, M), [0, 0])

    def test_an_accent_of_the_line_below(self):
        hat = self.g("&#x302;", 400, 410, w=24, up=50, down=-30)
        x = self.g("x", 402, 410, up=18, down=0)
        self.assertEqual(self.own(hat, x), [None, None])
        # a letter of the display over it changes nothing, one it may be drawn for keeps it
        self.assertEqual(self.own(hat, x, self.g("y", 402, 352)), [None, None, 0])
        self.assertEqual(self.own(hat, x, self.g("y", 412, 408, up=72)), [0, None, 0])
        # an accent of an extension font hangs, its baseline tells nothing: it stays where its centre is
        wide = self.g("&#x302;", 400, 410, w=24, up=50, down=-30, font="ABCDEF+CMEX10")
        self.assertEqual(self.own(wide, x), [0, None])


class JudgeAccents(unittest.TestCase):
    """An accent above a tight line box belongs to its base's line; a rendered accent the page has as ink only is
    measured against that ink (board 2103.01507 p118: MathPix's \\bar over the page's \\overline)."""
    ROUTE = "render"

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-acc-")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_bar_pairs_clean(self):
        res, out = _accent_case(self.tmp.name, "bar" + self.ROUTE, "The mean value $\\bar{M}$ of the sample in question.",
                                "The mean value \\(\\bar{M}\\) of the sample in question.", route=self.ROUTE)
        self.assertTrue([ln for ln in out if ln.startswith("G L0 &#xaf; &#xaf; ")], "the macron pairs")
        self.assertEqual((res["a_unpaired"], res["b_unpaired"], res["flagged"]), (0, 0, 0))

    def test_dropped_bar_leaves_the_page_macron_unpaired(self):
        res, out = _accent_case(self.tmp.name, "nobar" + self.ROUTE, "The mean value $\\bar{M}$ of the sample in question.",
                                "The mean value \\(M\\) of the sample in question.", route=self.ROUTE)
        self.assertIn("U L0 A &#xaf;", [" ".join(ln.split()[:4]) for ln in out])
        self.assertGreaterEqual(res["a_unpaired"], 1)

    def test_bar_over_a_drawn_overline_is_measured_on_ink(self):
        res, out = _accent_case(self.tmp.name, "over" + self.ROUTE, "The mean value $\\overline{M}$ of the sample in question.",
                                "The mean value \\(\\bar{M}\\) of the sample in question.", route=self.ROUTE)
        self.assertEqual(res["accents_on_ink"], 1)
        self.assertEqual(res["b_unpaired"], 0, "the rendered bar is not invented ink")


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class JudgeUnmappable(unittest.TestCase):
    """A character the judge cannot set is dropped from the snippet and counted (`unmappable`); the line compiles,
    its other glyphs pair, and the page's glyph stays unpaired original ink (pdfdrill 660ea83c writes U+FFFD)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-fffd-")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_replacement_character(self):
        res, out = _accent_case(self.tmp.name, "fffd", "The total of the sample is 42 units in all.",
                                "The total of the sample is 4� units in all.")
        self.assertEqual(res["not_compiled"], 0)
        self.assertEqual(res["unmappable"], 1)
        self.assertIn("U L0 A 2", [" ".join(ln.split()[:4]) for ln in out])                      # the page's glyph, unpaired, once
        self.assertEqual(res["flagged"], 0)
        self.assertGreaterEqual(res["glyphs"], 30)

    def test_character_pdflatex_cannot_set(self):
        res, out = _accent_case(self.tmp.name, "cyr", "The total of the sample is 42 units in all.",
                                "The total of the sample is 42 units in all ж.")
        self.assertEqual(res["not_compiled"], 0)
        self.assertIn("D U+0436 dropped (pdflatex cannot set it)", out)
        self.assertEqual(res["unmappable"], 1)
        self.assertEqual(res["flagged"], 0)


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class JudgeRuleInk(unittest.TestCase):
    """Non-glyph ink in formula lines (rules, fraction bars, vincula): a page rule the reading does not draw is
    MISSING, a rendered rule the page does not have is INVENTED (board 2103.01507 p118: \\overline, fractions)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-rule-")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def case(self, name, page, read):
        res, _ = _accent_case(self.tmp.name, name, page, read)
        return res["rules_a"], res["rules_missing"], res["rules_invented"]

    def test_overline_dropped_loses(self):
        self.assertEqual(self.case("o1", "The mean value $\\overline{M}$ of the sample in question.",
                                   "The mean value \\(M\\) of the sample in question."), (1, 1, 0))

    def test_overline_read_is_clean(self):
        self.assertEqual(self.case("o2", "The mean value $\\overline{M}$ of the sample in question.",
                                   "The mean value \\(\\overline{M}\\) of the sample in question."), (1, 0, 0))

    def test_fraction_bar(self):
        self.assertEqual(self.case("f1", "The ratio $\\frac{a+b}{c}$ of the sample in question.",
                                   "The ratio \\(\\frac{a+b}{c}\\) of the sample in question."), (1, 0, 0))
        self.assertEqual(self.case("s1", "The root $\\sqrt{x+y}$ of the sample in question.",
                                   "The root \\(x+y\\) of the sample in question.")[1], 1)

    def test_invented_overline(self):
        self.assertEqual(self.case("i1", "The mean value $M$ of the sample in question.",
                                   "The mean value \\(\\overline{M}\\) of the sample in question."), (0, 0, 1))

    def test_text_lines_are_not_examined(self):
        self.assertEqual(self.case("t1", "The mean value of the sample in question.",
                                   "The mean value of the sample in question."), (0, 0, 0))


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class JudgeRuleOwner(unittest.TestCase):
    """A page rule belongs to one line: an overline just under the line above is that lower line's (board
    2103.01507 p118 ours L26/L27)."""

    def test_overline_of_the_next_line(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-own-") as d:
            lines = ["The value $x+y$ is the sum of the two given parts here,",
                     "and $\\overline{M}$ is its closure in the space we use."]
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[10pt]{article}\n\\usepackage[margin=2.5cm]{geometry}\n\\pagestyle{empty}\n"
                         "\\begin{document}\n\\noindent\\raggedright\\baselineskip=10.5pt\n"
                         + "\\\\\n".join(lines) + "\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            # tight boxes from the glyphs themselves (mutool quads), as a MathPix-like reader draws them
            cs = judge.chars(pdf, 1, 1)[0]
            rows = {}
            for c in cs:
                rows.setdefault(round(c[2]), []).append(c)
            ys = sorted(rows)
            self.assertEqual(len(ys), 2, ys)
            wpt, hpt = judge.page_size(pdf, 1)
            k = 200 / 72
            reads = ["The value \\(x+y\\) is the sum of the two given parts here,",
                     "and \\(\\overline{M}\\) is its closure in the space we use."]
            doc = {"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k), "lines": []}]}
            for y, t in zip(ys, reads):
                g = rows[y]
                x0, y0 = min(c[3] for c in g), min(c[4] for c in g)
                x1, y1 = max(c[5] for c in g), max(c[6] for c in g)
                doc["pages"][0]["lines"].append({"type": "text", "text": t, "region": {
                    "top_left_x": int(x0 * k), "top_left_y": int(y0 * k), "width": int((x1 - x0) * k) + 1,
                    "height": int((y1 - y0) * k) + 1}})
            lj = os.path.join(d, "r.lines.json")
            with open(lj, "w") as fh:
                json.dump(doc, fh)
            os.makedirs(os.path.join(d, "w"))
            out = io.StringIO()
            res = judge.judge(pdf, 1, lj, os.path.join(d, "w"), out=out)
            self.assertEqual((res["rules_a"], res["rules_missing"]), (1, 0), out.getvalue()[-400:])


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class JudgeRuleNotMaths(unittest.TestCase):
    """The footnote rule above a footnote line read as "\\(^{1}\\) ..." is not a formula's rule (040123 p2 had it as
    one missing rule): inline maths only counts rules over a maths-font glyph."""

    def test_footnote_rule(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-fn-") as d:
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[10pt]{article}\n\\usepackage[margin=2.5cm,paperheight=8cm]{geometry}\n"
                         "\\pagestyle{empty}\n\\begin{document}\n\\noindent A plain line of text with a note."
                         "\\footnote{The note text in the footer of the page.}\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            cs = judge.chars(pdf, 1, 1)[0]
            rows = {}
            for c in cs:
                rows.setdefault(round(c[2] / 3), []).append(c)          # baselines; the superscripts join their row
            keys = sorted(rows, key=lambda r: min(c[2] for c in rows[r]))
            body = [c for c in cs if c[2] < 100]
            foot = [c for c in cs if c[2] >= 100]
            self.assertTrue(body and foot)
            wpt, hpt = judge.page_size(pdf, 1)
            k = 200 / 72
            def region(g):
                x0, y0 = min(c[3] for c in g), min(c[4] for c in g)
                x1, y1 = max(c[5] for c in g), max(c[6] for c in g)
                return {"top_left_x": int(x0 * k), "top_left_y": int(y0 * k), "width": int((x1 - x0) * k) + 1,
                        "height": int((y1 - y0) * k) + 1}
            doc = {"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k), "lines": [
                {"type": "text", "text": "A plain line of text with a note.\\(^{1}\\)", "region": region(body)},
                {"type": "text", "text": "\\(^{1}\\)The note text in the footer of the page.", "region": region(foot)}]}]}
            lj = os.path.join(d, "r.lines.json")
            with open(lj, "w") as fh:
                json.dump(doc, fh)
            os.makedirs(os.path.join(d, "w"))
            out = io.StringIO()
            res = judge.judge(pdf, 1, lj, os.path.join(d, "w"), out=out)
            self.assertEqual(res["rules_missing"], 0, [l for l in out.getvalue().splitlines() if l.startswith("R ")])


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class JudgeT1(unittest.TestCase):
    """The snippet is T1: \\guillemetright and \\TH are unavailable in OT1 (board lib:c9daf79960c3 p68, 3 lines did
    not compile), and an OT1 \\~N is a tilde glyph over an N where the page has one composed glyph."""

    def test_guillemets_thorn_and_composed_letters_pair(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-t1-") as d:
            text = "Der Preis »gut« und Þing in España, NIÑO hier."
            res, out = _accent_case(d, "t1", text, text, preamble="\\usepackage[T1]{fontenc}\n")
            self.assertEqual(res["not_compiled"], 0, [l for l in out if l.startswith("N ")])
            self.assertEqual(res["unmappable"], 0)
            self.assertEqual(res["flagged"], 0, [l for l in out if l.startswith("G ") and l.split()[8] == "1"])
            self.assertEqual(res["b_unpaired"], 0, [l for l in out if l.startswith("U ")])


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and os.path.exists(judge.INKCMP),
                     "needs " + ", ".join(TOOLS) + " and build/inkcmp")
class JudgeBornDigitalGlyph(JudgeBornDigital):
    """The glyph-raster route (CONTRACT unit 5) on the same page: every assertion of the rendered route holds, and
    the two routes flag the same glyphs of the planted reading."""
    ROUTE = "glyph"

    def test_routes_flag_the_same_glyphs(self):
        _, _, rows = self.planted_run()
        doc = copy.deepcopy(self.doc)
        for ln, (old, new) in zip(doc["pages"][0]["lines"], self.planted_run()[0]):
            ln["text"] = plant(ln["text"], old, new)
        lj = os.path.join(self.tmp.name, "routes.lines.json")
        with open(lj, "w") as fh:
            json.dump(doc, fh)
        os.makedirs(os.path.join(self.tmp.name, "routes"))
        out = io.StringIO()
        judge.judge(self.pdf, 1, lj, os.path.join(self.tmp.name, "routes"), out=out, route="render")
        render = [ln.split() for ln in out.getvalue().splitlines() if ln.startswith("G ")]
        # the routes differ where only the glyph route can see it: a plant whose outline has another number of
        # holes (e -> c), flagged here by the hole count, not reached by the render route's solid residual
        holes = {("e", "c")}
        self.assertEqual([r[1:5] + [r[8]] for r in rows if (r[2], r[3]) not in holes],
                         [r[1:5] + [r[8]] for r in render if (r[2], r[3]) not in holes])
        self.assertEqual([r[8] for r in rows if (r[2], r[3]) in holes], ["1"] * sum((r[2], r[3]) in holes for r in rows))

    def test_every_plant_is_flagged(self):
        """the goal the render route still misses (e -> c): the glyph route reaches it by the hole count"""
        _, _, rows = self.planted_run()
        self.assertEqual([(r[2], r[3], r[6]) for r in rows if r[4] == "0" and r[8] != "1"], [])


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and os.path.exists(judge.INKCMP),
                     "needs " + ", ".join(TOOLS) + " and build/inkcmp")
class JudgeAccentsGlyph(JudgeAccents):
    """the accent cases on the glyph-raster route: a bar over a drawn overline is measured on the page's ink"""
    ROUTE = "glyph"


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class JudgeBatch(unittest.TestCase):
    """`inkcmp-judge --batch` sets several pages' readings in one pdflatex run (compile_group); each page's output
    must equal its own run's, line for line -- also when one page holds a line that does not compile and a character
    pdflatex cannot set, which must not leak into the other page (each job keeps its own failures and drops)."""

    def test_batch_equals_one_page_at_a_time(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-batch-") as d:
            cases = [("clean", "The mean value of the sample, and 70\\% of it.",
                      "The mean value of the sample, and 70% of it."),
                     ("broken", "A line \\textbf{bold} with a macro and a sign here.",
                      "A line \\textbf{bold} with \\nosuchmacro and a sign ⟁ here."),
                     ("accent", "The mean value $\\overline{M}$ of the sample in question.",
                      "The mean value \\(\\bar{M}\\) of the sample in question.")]
            single, jobs = {}, []
            for name, page, read in cases:
                _accent_case(d, name, page, read)
                pdf, lj = os.path.join(d, name, "page.pdf"), os.path.join(d, name, "r.lines.json")
                wd1, wd2 = os.path.join(d, name, "one"), os.path.join(d, name, "batch")
                os.makedirs(wd1)
                out = io.StringIO()
                judge.judge(pdf, 1, lj, wd1, out=out, setter=False)   # pdflatex grouping is what this tests
                single[name] = out.getvalue()
                jobs.append((pdf, 1, lj, wd2))
            st = judge.judge_batch(jobs, bwd=os.path.join(d, "b"), setter=False)
            self.assertEqual(st["batched"], 3)
            self.assertEqual(st["groups"], 1, "one preamble, one pdflatex run")
            for (name, _, _), job in zip(cases, jobs):
                with open(os.path.join(job[3], "judge.out"), encoding="utf-8") as fh:
                    self.assertEqual(fh.read(), single[name], name)
            self.assertIn("NOT_COMPILED", single["broken"])
            self.assertIn("D U+", single["broken"], "the character pdflatex cannot set is dropped there")
            self.assertNotIn("NOT_COMPILED", single["clean"] + single["accent"])
            self.assertNotIn("D U+", single["clean"] + single["accent"], "and nowhere else")

    def test_the_groups_pdfs_are_not_cached(self):
        # the groups' PDFs are made once, in bwd: kept out of tool's cache, while the pages' own PDFs are kept for
        # their other columns (a warm board batch wrote 184 entries no run asks again, 30e9190)
        with tempfile.TemporaryDirectory(prefix="test-judge-batch-cache-") as d:
            jobs = []
            for name, page, read in (("a", "The mean value of the sample.", "The mean value of the sample."),
                                     ("b", "A second page of the sample.", "A second page of the sample.")):
                _accent_case(d, name, page, read)
                jobs.append((os.path.join(d, name, "page.pdf"), 1, os.path.join(d, name, "r.lines.json"),
                             os.path.join(d, name, "batch")))
            bwd, cache = os.path.join(d, "b"), os.path.join(d, "cache")
            wrote = {"bwd": 0, "page": 0}
            real = tool.cached

            def watch(args, inputs, **k):
                n = len(os.listdir(cache)) if os.path.isdir(cache) else 0
                r = real(args, inputs, **k)
                if (len(os.listdir(cache)) if os.path.isdir(cache) else 0) > n:
                    wrote["bwd" if any(os.path.abspath(f).startswith(bwd + os.sep) for f in inputs) else "page"] += 1
                return r
            with mock.patch.object(tool, "DIR", cache), mock.patch.object(tool, "SCRATCH", []), \
                    mock.patch.object(tool, "cached", side_effect=watch):
                st = judge.judge_batch(jobs, bwd=bwd, setter=False)
                self.assertEqual(tool.SCRATCH, [])
            self.assertEqual(st["groups"], 1)
            self.assertEqual(wrote["bwd"], 0, "a group's PDF kept in the cache")
            self.assertGreater(wrote["page"], 0, "the pages' own calls are kept")

    def test_trailing_backslash_does_not_leak(self):
        """a reading line that ends in a backslash (MathPix "(solution*\\") swallowed its own \\end{pline}: the group
        ended inside it, and the error pdflatex reports at \\end{document} was booked on whichever job's line came
        last in the group (board 49-job batch: lib:4859edad9294 p1287 line 25 NOT_COMPILED, ours 0.0435 -> 0.0625).
        Every job's judge.out is the same alone, in a group of two, and with the order reversed."""
        with tempfile.TemporaryDirectory(prefix="test-judge-batch-bs-") as d:
            cases = [("slash", "Results of the solution and of the rest.", "Results of the solution and of the rest\\"),
                     ("last", "The mean value of the sample, and the rest of it.",
                      "The mean value of the sample, and the rest of it.")]
            single, jobs = {}, []
            for name, page, read in cases:
                _accent_case(d, name, page, read)
                pdf, lj = os.path.join(d, name, "page.pdf"), os.path.join(d, name, "r.lines.json")
                os.makedirs(os.path.join(d, name, "one"))
                out = io.StringIO()
                judge.judge(pdf, 1, lj, os.path.join(d, name, "one"), out=out, setter=False)
                single[name] = out.getvalue()
                jobs.append((pdf, 1, lj))
            self.assertNotIn("NOT_COMPILED", single["slash"] + single["last"])
            for tag, order in (("fwd", jobs), ("rev", jobs[::-1])):
                js = [j + (os.path.join(os.path.dirname(j[0]), tag),) for j in order]
                st = judge.judge_batch(js, bwd=os.path.join(d, "b-" + tag), setter=False)
                self.assertEqual((st["batched"], st["groups"]), (2, 1))
                for j in js:
                    name = os.path.basename(os.path.dirname(j[0]))
                    with open(os.path.join(j[3], "judge.out"), encoding="utf-8") as fh:
                        self.assertEqual(fh.read(), single[name], (tag, name))

    def test_a_judged_page_is_released_and_memory_is_checked(self):
        """judge_batch keeps a page's side for its other columns and drops it after its last (drillgroup memory rule,
        2026-12-10: _STEXT and the memo grew over a whole batch). Over RSS_LIMIT it drops all it keeps between pages,
        and every judge.out is as before; under MEM_FLOOR it stops before the first page"""
        with tempfile.TemporaryDirectory(prefix="test-judge-batch-mem-", dir=os.environ.get("TMPDIR")) as d:
            cases = [("clean", "The mean value of the sample, and 70\\% of it.",
                      "The mean value of the sample, and 70% of it."),
                     ("accent", "The mean value $\\overline{M}$ of the sample in question.",
                      "The mean value \\(\\bar{M}\\) of the sample in question.")]
            for name, page, read in cases:
                _accent_case(d, name, page, read)
            jobs = lambda tag: [(os.path.join(d, n, "page.pdf"), 1, os.path.join(d, n, "r.lines.json"),
                                 os.path.join(d, n, tag + str(k))) for n, k in (("clean", 0), ("clean", 1), ("accent", 0))]
            seen, real = [], judge.judge

            def spy(a, *x, **k):
                seen.append((os.path.basename(os.path.dirname(a)), k.get("compiler") is not None,
                             {os.path.basename(os.path.dirname(key[1])) for key in judge._MEMO}))
                return real(a, *x, **k)
            with mock.patch.object(judge, "judge", spy):
                st = judge.judge_batch(jobs("a"), bwd=os.path.join(d, "ba"), setter=False)
            self.assertEqual(st["batched"], 3)
            last = [m for n, c, m in seen if c][-3:]          # the second pass: clean, clean, accent
            self.assertEqual([n for n, c, m in seen if c][-3:], ["clean", "clean", "accent"])
            self.assertIn("clean", last[1])                   # the page's second column reads its kept side
            self.assertNotIn("clean", last[2])                # and after it the page is gone
            outs = lambda tag: [open(os.path.join(j[3], "judge.out"), encoding="utf-8").read() for j in jobs(tag)]
            with mock.patch.object(judge, "RSS_LIMIT", 0):
                st = judge.judge_batch(jobs("r"), bwd=os.path.join(d, "br"), setter=False)
            self.assertGreater(st["memory_released"], 0)
            self.assertEqual(outs("r"), outs("a"))
            with mock.patch.object(judge, "MEM_FLOOR", 1 << 62):
                with self.assertRaises(judge.MemoryFloor):
                    judge.judge_batch(jobs("f"), bwd=os.path.join(d, "bf"), setter=False)
            self.assertFalse(any(os.path.exists(os.path.join(j[3], "judge.out")) for j in jobs("f")))

    def test_latex_text_trailing_backslash(self):
        self.assertEqual(judge.latex_text("solution*\\"), "solution*\\textbackslash{}")
        self.assertEqual(judge.latex_text("a \\(x\\) b"), "a \\(x\\) b")


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))

class ScanBatch(unittest.TestCase):
    """`inkcmp-judge --batch --route scan` sets the jobs' lines in one pdflatex run per preamble and renders the
    group's PDF once (ALGORITHM.md); each job's judge.out equals its own run's. Each test was first seen red on the
    planted fault named in it"""
    CASES = [("clean", "The mean value of the sample, and 70\\% of it.", "The mean value of the sample, and 70% of it."),
             ("broken", "A line \\textbf{bold} with a macro and a sign here.",
              "A line \\textbf{bold} with \\nosuchmacro and a sign \u27c1 here."),
             ("accent", "The mean value $\\overline{M}$ of the sample in question.",
              "The mean value \\(\\bar{M}\\) of the sample in question.")]

    def cases(self, d):
        single, jobs = {}, []
        for name, page, read in self.CASES:
            _accent_case(d, name, page, read, route="scan")
            pdf, lj = os.path.join(d, name, "page.pdf"), os.path.join(d, name, "r.lines.json")
            os.makedirs(os.path.join(d, name, "one"))
            out = io.StringIO()
            judge.judge(pdf, 1, lj, os.path.join(d, name, "one"), out=out, route="scan")
            single[name] = out.getvalue()
            jobs.append((pdf, 1, lj))
        return single, jobs

    def outs(self, js):
        out = []
        for j in js:
            with open(os.path.join(j[3], "judge.out"), encoding="utf-8") as fh:
                out.append(fh.read())
        return out

    def test_one_run_per_preamble_equals_one_page_at_a_time(self):
        # faults: the batch's compiler not handed to the scan route (batched 0, three runs); the lines asked for
        # after the page work (each page rendered twice: once in the collecting pass); the group's PDF rendered per
        # job (no memo, or the memo released while a job still reads it)
        with tempfile.TemporaryDirectory(prefix="test-scan-batch-", dir=os.environ.get("TMPDIR")) as d:
            single, jobs = self.cases(d)
            self.assertIn("UNSETTABLE", single["broken"])       # a job whose one line cannot be set
            js = [j + (os.path.join(os.path.dirname(j[0]), "batch"),) for j in jobs]
            bwd = os.path.join(d, "b")
            seen, real = [], scanjudge.render

            def spy(pdf, prefix, first=None, dpi=scanjudge.DPI):
                seen.append((os.path.abspath(pdf).startswith(bwd + os.sep), dpi))
                return real(pdf, prefix, first, dpi)
            with mock.patch.object(scanjudge, "render", spy):
                st = judge.judge_batch(js, route="scan", bwd=bwd)
            self.assertEqual((st["batched"], st["groups"]), (3, 1), "one preamble, one pdflatex run")
            self.assertEqual(self.outs(js), [single[n] for n, _, _ in self.CASES])
            self.assertEqual(seen.count((False, scanjudge.DPI)), 3, "each page rendered once")
            self.assertEqual(seen.count((True, scanjudge.SNIP_DPI)), 1, "the group's lines rendered once")

    def test_the_readings_of_one_page_share_its_side(self):
        # three readings of one page: the page is rendered and its fit taken once, and each judge.out is its own
        # run's in both orders (a reading that changed the shared side would show in the next). faults: the side not
        # memoised (three renders); the fit not memoised (three fits); release dropping the side before the page's
        # last job (two renders); each component normalised once per page, whoever asks (faults: `_shape_of`'s dict
        # not kept; no dict shared across the page's readings)
        with tempfile.TemporaryDirectory(prefix="test-scan-batch-side-", dir=os.environ.get("TMPDIR")) as d:
            page = "The mean value of the sample, and the rest of it here."
            _accent_case(d, "p", page, page, route="scan")
            pdf, lj0 = os.path.join(d, "p", "page.pdf"), os.path.join(d, "p", "r.lines.json")
            with open(lj0, encoding="utf-8") as fh:
                doc = json.load(fh)
            single, jobs = {}, []
            for name, text in (("right", page), ("wrong", page.replace("mean", "moan")),
                               ("unset", page.replace("rest", "rest \u27c1"))):
                doc["pages"][0]["lines"][0]["text"] = text
                lj = os.path.join(d, "p", name + ".lines.json")
                with open(lj, "w", encoding="utf-8") as fh:
                    json.dump(doc, fh)
                os.makedirs(os.path.join(d, "p", "one-" + name))
                out = io.StringIO()
                judge.judge(pdf, 1, lj, os.path.join(d, "p", "one-" + name), out=out, route="scan")
                single[name] = out.getvalue()
                jobs.append((name, lj))
            self.assertEqual(len(set(single.values())), 3, "three readings, three outputs")
            asked, norm1, real_of, real_norm1 = [], [], scanjudge._shape_of, scanjudge._normalise_box

            def of(A, mask, j, feats):
                asked.append(j)
                return real_of(A, mask, j, feats)

            def count1(*a):
                norm1.append(1)
                return real_norm1(*a)
            os.makedirs(os.path.join(d, "p", "count"))
            with mock.patch.object(scanjudge, "_shape_of", of), mock.patch.object(scanjudge, "_normalise_box", count1):
                judge.judge(pdf, 1, jobs[0][1], os.path.join(d, "p", "count"), out=io.StringIO(), route="scan")
            alone = len(norm1)
            self.assertGreater(len(asked), len(set(asked)), "the fixture's components are asked for more than once")
            self.assertEqual(alone, len(set(asked)), "each component normalised once in one run")
            for tag, order in (("fwd", jobs), ("rev", jobs[::-1])):
                js = [(pdf, 1, lj, os.path.join(d, "p", tag + "-" + n)) for n, lj in order]
                seen, fits, real, real_fit = [], [], scanjudge.render, scanjudge.page_fit

                def spy(f, prefix, first=None, dpi=scanjudge.DPI):
                    seen.append((os.path.abspath(f) == os.path.abspath(pdf), dpi))
                    return real(f, prefix, first, dpi)

                def fit(*a):
                    fits.append(1)
                    return real_fit(*a)
                norm, real_norm = [], scanjudge._normalise_box

                def count(*a):
                    norm.append(1)
                    return real_norm(*a)
                with mock.patch.object(scanjudge, "render", spy), mock.patch.object(scanjudge, "page_fit", fit), \
                        mock.patch.object(scanjudge, "_normalise_box", count):
                    judge.judge_batch(js, route="scan", bwd=os.path.join(d, "b-" + tag))
                self.assertEqual(seen.count((True, scanjudge.DPI)), 1, (tag, "the page rendered once"))
                self.assertEqual(len(fits), 1, (tag, "its fit taken once"))
                self.assertEqual(self.outs(js), [single[n] for n, _ in order], tag)
                self.assertLessEqual(len(norm), alone, (tag, "three readings normalise no more than one alone"))

    def test_a_reading_is_decoded_once_per_batch(self):
        # one lines.json named by two jobs: decoded once over both jobs and both passes, each judge.out its own run's.
        # faults: no memo (four decodes); release dropping it after the first job (two)
        with tempfile.TemporaryDirectory(prefix="test-scan-batch-json-", dir=os.environ.get("TMPDIR")) as d:
            page = "The mean value of the sample, and the rest of it here."
            _accent_case(d, "p", page, page.replace("mean", "moan"), route="scan")
            pdf, lj = os.path.join(d, "p", "page.pdf"), os.path.join(d, "p", "r.lines.json")
            os.makedirs(os.path.join(d, "p", "one"))
            out = io.StringIO()
            judge.judge(pdf, 1, lj, os.path.join(d, "p", "one"), out=out, route="scan")
            js = [(pdf, 1, lj, os.path.join(d, "p", "j%d" % k)) for k in range(2)]
            reads, real = [], scanjudge._read_json

            def spy(path):
                reads.append(path)
                return real(path)
            with mock.patch.object(scanjudge, "_read_json", spy):
                judge.judge_batch(js, route="scan", bwd=os.path.join(d, "b"))
            self.assertEqual(len(reads), 1, "decoded once")
            self.assertEqual(self.outs(js), [out.getvalue()] * 2)

    def test_a_group_out_of_step_sets_each_job_alone(self):
        # fault: a job left without a compiler is given none of its own (`_set_alone` not the default)
        with tempfile.TemporaryDirectory(prefix="test-scan-batch-alone-", dir=os.environ.get("TMPDIR")) as d:
            single, jobs = self.cases(d)
            js = [j + (os.path.join(os.path.dirname(j[0]), "alone"),) for j in jobs]
            with mock.patch.object(judge, "in_step", lambda *a: False):
                st = judge.judge_batch(js, route="scan", bwd=os.path.join(d, "b"))
            self.assertEqual((st["groups_out_of_step"], st["alone"]), (1, 3))
            self.assertEqual(self.outs(js), [single[n] for n, _, _ in self.CASES])

class JudgeSetter(unittest.TestCase):
    """A page without formula lines is set in the page's own font program (inkdrill/setter.py), not by pdflatex:
    a clean reading has no flag, a planted letter is flagged, a character the page never printed comes from the TeX
    tree's Type 1 of the same font, and a page with a formula line is still set by pdflatex."""

    def run_case(self, d, name, page, read, preamble=""):
        res, out = _accent_case(d, name, page, read, preamble)
        return res, "\n".join(out)

    def test_setter_clean_planted_fallback_and_formula(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-setter-") as d:
            line = "Hilbert and Noether wrote about rings, fields and their ideals here."
            res, out = self.run_case(d, "clean", line, line)
            self.assertEqual(res.get("setter"), 1, out[:300])
            self.assertIn("set by setter", out)
            self.assertEqual((res["flagged"], res["a_unpaired"], res["b_unpaired"]), (0, 0, 0))
            res, out = self.run_case(d, "plant", line, line.replace("rings", "rinqs"))
            self.assertEqual(res.get("setter"), 1)
            self.assertGreaterEqual(res["flagged"], 1, "the planted q is flagged")
            # 'Q' and 'z' are not on the page: from cmr10.pfb (the page's font is a subset)
            res, out = self.run_case(d, "fallback", line, line.replace("rings", "Qings").replace("fields", "fieldz"))
            self.assertEqual(res.get("setter"), 1, "the subset gap is filled from the TeX tree")
            self.assertGreaterEqual(res["flagged"], 2)
            res, out = self.run_case(d, "formula", "Let $x$ be a ring here.", "Let \\(x\\) be a ring here.")
            self.assertNotIn("setter", res)
            self.assertIn("set by pdflatex", out)

    def test_text_face_commands_set_in_the_face(self):
        """a reading's \\textbf{..} (pdfdrill 35340ad3 writes the face into the text) is set in the page's bold font,
        never as the characters \\ t e x t b f { }: board 2311.09533v3 p10 gained 9 or 18 unpaired B glyphs on 7
        lines (b_unpaired 5 -> 86). The same line read without the command pairs as many glyphs, and is flagged in
        style only where the face was not read."""
        with tempfile.TemporaryDirectory(prefix="test-judge-faces-") as d:
            page = "\\textbf{Query:} where did the rings and \\textit{fields} go here."
            times = "\\usepackage{times}\n"                 # the board page's Nimbus: its TeX-tree copy has a backslash
            res, out = self.run_case(d, "plain", page, "Query: where did the rings and fields go here.", times)
            self.assertEqual(res.get("setter"), 1, out[:300])
            self.assertGreaterEqual(res["style"], 6, "read without its face, Query: and fields are style findings")
            nested = "\\textbf{Query\\textit{:}} where did the rings and \\textit{fields} go here."
            for name, read, style in (("faced", page, 0), ("nested", nested, 1)):   # the colon read bold italic
                rf, out = self.run_case(d, name, page, read, times)
                self.assertEqual(rf.get("setter"), 1, out[:300])
                self.assertEqual((rf["a_unpaired"], rf["b_unpaired"]), (res["a_unpaired"], res["b_unpaired"]), name)
                self.assertEqual((rf["glyphs"], rf["glyph"], rf["style"]), (res["glyphs"], 0, style), name)

    def test_texttt_on_a_cmtt_page_is_set_in_cmtt(self):
        """a CMTT page's \\texttt is set in OT1 cmtt, not T1's cm-super sftt: board lib:d68e0271bd4d p334 (CMTT8
        at 7 pt, pdflatex route) had 10 glyph findings, m and -, in typewriter lines that read the face right"""
        with tempfile.TemporaryDirectory(prefix="test-judge-tt-") as d:
            fam, pre = judge.font_preamble(*self.page(d, "cmtt"))
            self.assertIn(judge.OT1_TT, pre)
            page = "{\\scriptsize \\texttt{metadata dc-element m-m mm--m} 92 DC $x$}"
            res, out = self.run_case(d, "tt", page, "\\texttt{metadata dc-element m-m mm--m} 92 DC \\(x\\)")
            self.assertIn("set by pdflatex", out)
            self.assertEqual((res["a_unpaired"], res["b_unpaired"], res["glyph"], res["style"]), (0, 0, 0, 0),
                             [ln for ln in out.split("\n") if ln.startswith("G ") and ln.split()[8] == "1"])

    def test_texttt_on_an_inconsolata_page_is_set_in_inconsolata(self):
        """a page whose typewriter is \\usepackage{inconsolata}'s zi4 (Inconsolatazi4-Regular) has its \\texttt set in
        zi4, not cm-super's sftt: held-out2 2024.emnlp-main.153 p6 ours (Times, a URL in Inconsolata) had all 26 of
        its typewriter glyphs flagged in shape; eqlists arxiv.2405.07987 p8 \\texttt{pos} in maths likewise"""
        with tempfile.TemporaryDirectory(prefix="test-judge-zi4-") as d:
            line = "See \\texttt{https://github.com/pos-neg} for $P(\\texttt{pos} \\mid x_a)$ here."
            pre = "\\usepackage{times}\n\\usepackage{inconsolata}\n"
            res, out = self.run_case(d, "zi4", line, "See \\texttt{https://github.com/pos-neg} for "
                                                      "\\(P(\\texttt{pos} \\mid x_a)\\) here.", pre)
            self.assertIn("set by pdflatex", out)
            zi4 = [ln for ln in out.split("\n") if ln.startswith("G ") and "Inconsolata" in ln]
            self.assertEqual(len(zi4), 29, "the typewriter glyphs are paired: 26 of the URL, 3 of pos")
            self.assertEqual((res["a_unpaired"], res["b_unpaired"], res["glyph"], res["style"]), (0, 0, 0, 0),
                             [ln for ln in out.split("\n") if ln.startswith("G ") and ln.split()[-1] != "-"])
            self.assertIn(judge.INCONSOLATA, judge.font_preamble(os.path.join(d, "zi4", "page.pdf"), 1)[1])
            _accent_case(d, "cm", "Some \\texttt{typewriter} text.", "Some text.")   # a CMTT page: none
            self.assertNotIn(judge.INCONSOLATA, judge.font_preamble(os.path.join(d, "cm", "page.pdf"), 1)[1])

    def test_a_page_no_family_sets_is_judged_on_its_text_in_a_stand_in(self):
        """a page whose text faces no family sets, which neither the setter nor its own programs set, is set in a
        stand-in family (STATUS OK_STANDIN; FONT_UNMAPPED and no number before: held-out lib:23273a9ca353 p1, Adobe
        Caecilia, and four more board pages). A right reading has no shape finding in the unmapped face; a wrong
        character there is still a glyph finding; the pairs and page glyphs in it are counted (coordinator,
        2026-12-11)"""
        with tempfile.TemporaryDirectory(prefix="test-judge-standin-") as d:
            line = "Hilbert wrote about rings and $x + 1$ fields there."
            pre = "\\usepackage{bookman}\n"            # URW Bookman: no FAMILIES entry
            self.assertEqual(judge.font_preamble(*self.page_of(d, "page", line, pre))[0], "unmapped")
            run = lambda name, read: (lambda r: (r[0], "\\n".join(r[1])))(_accent_case(d, name, line, read, pre, "glyph"))
            res, out = run("right", line.replace("$x + 1$", "\\(x + 1\\)"))   # the board's route
            self.assertIn("STATUS OK_STANDIN", out)
            self.assertIn("# unmapped share", out)
            self.assertGreaterEqual(res["unmapped"], 35, "the Bookman pairs are counted")
            self.assertGreaterEqual(res["unmapped_glyphs"], res["unmapped"])
            self.assertEqual((res["a_unpaired"], res["b_unpaired"], res["glyph"]), (0, 0, 0),
                             [ln for ln in out.split("\n") if ln.startswith("G ") and ln.split()[-1] != "-"])
            res, out = run("wrong", line.replace("$x + 1$", "\\(x + 1\\)").replace("rings", "rinqs"))
            self.assertIn("STATUS OK_STANDIN", out)
            self.assertGreaterEqual(res["glyph"], 1, "the planted q is a finding in the unmapped face too")

    def test_an_admitted_page_is_set_at_its_own_maths_sizes(self):
        """a page no family sets, set in its own programs (`admitted`), takes its maths sizes as any page does: they were
        worked out and not declared (held-out fncom-16-1078150 p3: subscripts at 7.6 pt drawn at LaTeX's 6). A page
        set in a stand-in family had them, and has them once"""
        with tempfile.TemporaryDirectory(prefix="test-judge-admitted-") as d:
            line = "Hilbert wrote $a_n + b_m + c_k + x_i + y_j + z_l + u_s$ about rings and fields there."
            pre = "\\usepackage[T1]{fontenc}\\renewcommand{\\rmdefault}{bch}\\DeclareMathSizes{10}{10}{8}{6}\n"   # Charter
            read = re.sub(r"\$(.*?)\$", r"\\(\1\\)", line)
            keep = judge.ADMIT_ALL
            try:
                for judge.ADMIT_ALL, name in ((True, "own"), (False, "standin")):
                    res, _ = _accent_case(d, name, line, read, pre, "glyph", setter=False)
                    with open([f for f in glob.glob(os.path.join(d, name, "**", "lines.tex"), recursive=True)][0]) as fh:
                        tex = fh.read()
                    self.assertEqual("\\pdfmapline{+O" in tex, judge.ADMIT_ALL)
                    self.assertEqual(len(re.findall(r"\\DeclareMathSizes\{[\d.]+\}\{[\d.]+\}\{8(?:\.\d*)?\}", tex)), 1, name)
                    if judge.ADMIT_ALL:
                        self.assertEqual((res["glyph"], res["a_unpaired"], res["b_unpaired"]), (0, 0, 0))
            finally:
                judge.ADMIT_ALL = keep

    #: a page whose formulas take digits, ( and ) from its text face, as a publisher's page in MinionPro does
    OWN_DIGITS = ("\\usepackage[T1]{fontenc}\\renewcommand{\\rmdefault}{bch}\\DeclareSymbolFont{pd}{T1}{bch}{m}{n}"
                  + "".join("\\DeclareMathSymbol{%d}{\\mathalpha}{pd}{`%d}" % (d, d) for d in range(10))
                  + "\\DeclareMathSymbol{(}{\\mathopen}{pd}{40}\\DeclareMathSymbol{)}{\\mathclose}{pd}{41}"
                  "\\DeclareMathAlphabet{\\mathbf}{T1}{bch}{b}{n}\\DeclareMathAlphabet{\\mathit}{T1}{bch}{m}{it}\n")

    def test_a_word_processors_superscripts_keep_their_size(self):
        """held-out lib:a66626da9d06 p197: footnote marks at 0.6 of the text, set at LaTeX's 0.7 in the page's own face"""
        with tempfile.TemporaryDirectory(prefix="test-judge-marks-") as d:
            page = "Hilbert$^{20}$ wrote about rings$^{21}$ and fields$^{23}$ with Emmy Noether and others there."
            pre = self.OWN_DIGITS + "\\DeclareMathSizes{10}{10}{6}{5}\n"
            res, got = self.own_digits(d, "right", page, page, pre)
            self.assertEqual((res["glyph"], [g for g in got if g[-1] == "g"]), (0, []))
            res, got = self.own_digits(d, "wrong", page, page.replace("23", "28"), pre)
            self.assertEqual(res["glyph"], 1)

    def own_digits(self, d, name, page, read, pre=None, font="", chars="()"):
        """(res, the last field of each digit's G line, as "page>read:field"; and of `chars`'s)"""
        keep = judge.ADMIT_ALL
        judge.ADMIT_ALL = True
        try:
            res, out = _accent_case(d, name, page, re.sub(r"\$(.*?)\$", r"\\(\1\\)", read), pre or self.OWN_DIGITS, "glyph",
                                    setter=False)
        finally:
            judge.ADMIT_ALL = keep
        g = [ln.split() for ln in out if ln.startswith("G ")]
        return res, ["%s>%s:%s" % (f[2], f[3], f[-1]) for f in g if f[2].isdigit() or f[2] in chars]

    def test_a_formulas_digits_are_set_in_the_pages_own_face(self):
        """held-out fncom-16-1078150 p3 (MinionPro), lib:a5bfafbb1e44 p8 (Charis): the print takes a formula's digits and
        parentheses from its text face, the judge set them in the maths font, and each right one was a glyph finding (70
        of ours, 70 of MathPix's on the first). What the reading gets wrong there is still a finding"""
        right = "Hilbert wrote $x_1 + 2y(4 + z) = 35$ and $\\hat{a} + 68 = 79$ about rings and fields there."
        with tempfile.TemporaryDirectory(prefix="test-judge-digits-") as d:
            res, got = self.own_digits(d, "right", right, right)
            self.assertEqual(got, ["1>1:-", "2>2:-", "(>(:-", "4>4:-", ")>):-", "3>3:-", "5>5:-", "6>6:-", "8>8:-", "7>7:-",
                                   "9>9:-"])
            self.assertEqual([res[k] for k in ("glyph", "style", "a_unpaired", "b_unpaired")], [0] * 4)
            with mock.patch.object(judge, "own_maths", lambda cs, fams: (None, ())):
                res, got = self.own_digits(d, "before", right, right)
            self.assertGreaterEqual(sum(g.endswith(":g") for g in got), 8, "the fixture has the fault")
            for k, (x, y) in enumerate((("2y", "3y"), ("35", "36"), ("68", "63"), ("x_1", "x_7"), ("79", "19"))):
                res, got = self.own_digits(d, "wrong%d" % k, right, right.replace(x, y))
                self.assertGreaterEqual(res["glyph"] + res["a_unpaired"], 1, (x, y, got))
                self.assertFalse([g for g in got if g[0] != g[2] and not g.endswith(":g")], (x, y))
            res, _ = self.own_digits(d, "accent", right, right.replace("\\hat{a}", "a"))
            self.assertGreaterEqual(res["a_unpaired"] + res["glyph"], 1, "a lost accent")
            # a digit the page prints bold or italic, read upright, and the other way round
            for alph in ("mathbf", "mathit"):
                odd = right.replace("35", "\\%s{35}" % alph)
                for name, page, read in (("print", odd, right), ("read", right, odd)):
                    res, got = self.own_digits(d, alph + name, page, read)
                    self.assertEqual([g[-1] for g in got if g[0] in "35"], ["s", "s"], (alph, name, got))
                    self.assertEqual(sum(g[-1] != "-" for g in got), 2, "and no other digit")
            # the page's formula digits are Computer Modern's, its text's Charter: the text's do not decide for them
            cm = "\\usepackage[T1]{fontenc}\\renewcommand{\\rmdefault}{bch}\n"
            line = "In 1998 and 2003 we had $x_1 + 4y = 35$ for rings there."
            res, got = self.own_digits(d, "cm", line, line, pre=cm)
            self.assertEqual([res[k] for k in ("glyph", "style")], [0, 0], got)

    def test_a_formulas_brackets_and_commas_are_set_in_the_pages_own_face(self):
        """held-out fncom-16-1078150 p3 again: the print's [ ] and commas in formulas are MinionPro's, the judge set them
        from the maths fonts, and each right one was a finding (20 glyph, 34 style in ours). A wrong one still is"""
        right = "Hilbert wrote $[x_1, y] + [a, b] = c$ and $f(u, v)$ about rings and fields there"
        punct = self.OWN_DIGITS.rstrip("\n") + "".join("\\DeclareMathSymbol{%s}{\\%s}{pd}{%d}" % (c, k, ord(c)) for c, k in (
            ("[", "mathopen"), ("]", "mathclose"), (",", "mathpunct"), (";", "mathpunct"))) + "\n"
        with tempfile.TemporaryDirectory(prefix="test-judge-punct-") as d:
            # a page whose formulas take [ ] and , from Computer Modern beside its own digits: they stay CM's
            res, got = self.own_digits(d, "cm", right, right, chars="[],")
            self.assertEqual([res[k] for k in ("glyph", "style", "a_unpaired", "b_unpaired")], [0] * 4, got)
            res, got = self.own_digits(d, "right", right, right, punct, chars="[],")
            self.assertEqual([g for g in got if g[0] in "[],"], ["[>[:-", ",>,:-", "]>]:-", "[>[:-", ",>,:-", "]>]:-", ",>,:-"])
            self.assertEqual([res[k] for k in ("glyph", "style", "a_unpaired", "b_unpaired")], [0] * 4, got)
            with mock.patch.object(judge, "OWN_KINDS", judge.OWN_KINDS[:2]):
                res, got = self.own_digits(d, "before", right, right, punct, chars="[],")
            self.assertGreaterEqual(sum(g[-1] != "-" for g in got if g[0] in "[],"), 5, ("the fixture has the fault", got))
            res, got = self.own_digits(d, "semicolon", right, right.replace("y]", "y;]").replace("x_1,", "x_1;"), punct,
                                       chars="[],;")
            self.assertIn(",>;:g", got)
            res, got = self.own_digits(d, "parens", right, right.replace("[a, b]", "(a, b)"), punct, chars="[]")
            self.assertEqual([g for g in got if g[0] != g[2]], ["[>(:g", "]>):g"])
            res, _ = self.own_digits(d, "lost", right, right.replace("u, v", "u v"), punct, chars="")
            self.assertEqual(res["a_unpaired"], 1, "a lost comma")

    def test_a_formulas_letters_are_set_in_the_pages_own_italic(self):
        """held-out fncom-16-1078150 p3 (MinionPro-It), lib:a5bfafbb1e44 p8 (CharisSIL-Italic): the print takes a
        formula's letters from its text italic, the judge set them in CMMI, and each right one was a style finding (114
        in ours on the first). A wrong letter, a lost accent and an upright or bold letter are still findings"""
        right = "Hilbert wrote $x_1 + 2y = ab$ and $\\hat{a} + c = d$ about rings and fields there"
        let = self.OWN_DIGITS.rstrip("\n") + "\\DeclareSymbolFont{pl}{T1}{bch}{m}{it}" + "".join(
            "\\DeclareMathSymbol{%s}{\\mathalpha}{pl}{`%s}" % (c, c) for c in "abcdoxy") + "\n"
        with tempfile.TemporaryDirectory(prefix="test-judge-letters-") as d:
            # a page whose formulas take their letters from CMMI beside its own digits: they stay CMMI's
            res, got = self.own_digits(d, "cm", right, right, chars="xyabcd")
            self.assertEqual([res[k] for k in ("glyph", "style", "a_unpaired", "b_unpaired")], [0] * 4, got)
            res, got = self.own_digits(d, "right", right, right, let, chars="xyabcd")
            self.assertEqual([g for g in got if g[-1] != "-"], [], "the formulas' 9 letters and the text's")
            self.assertEqual([res[k] for k in ("glyph", "style", "a_unpaired", "b_unpaired")], [0] * 4, got)
            with mock.patch.object(judge, "OWN_KINDS", tuple(k for k in judge.OWN_KINDS if k[0] != "letters")):
                res, got = self.own_digits(d, "before", right, right, let, chars="xyabcd")
            self.assertGreaterEqual(sum(g[-1] != "-" for g in got if g[0] in "xyabcd"), 6, ("the fixture has the fault", got))
            res, got = self.own_digits(d, "wrong", right, right.replace("ab", "ad"), let, chars="xyabcd")
            self.assertIn("b>d:g", got)
            res, _ = self.own_digits(d, "accent", right, right.replace("\\hat{a}", "a"), let, chars="")
            self.assertGreaterEqual(res["a_unpaired"] + res["glyph"], 1, "a lost accent")
            # a CID font names no glyph (lib:a5bfafbb1e44 p8's Charis): b read o at 4.5 pt, both sides the page's own
            # program, solid 5 as there (the page has an italic o)
            tiny = "Hilbert wrote {\\fontsize{4.5}{5}\\selectfont $x + b + o = d$} about rings and fields there"
            with mock.patch.object(judge, "twin_strict", lambda *a: False):
                res, got = self.own_digits(d, "tiny", tiny, tiny, let, chars="bo")
                self.assertEqual([g for g in got if g[-1] != "-"], [])
                res, got = self.own_digits(d, "tinyo", tiny, tiny.replace("+ b +", "+ o +"), let, chars="bo")
                self.assertIn("b>o:g", got)
            for name, read in (("upright", right.replace("= ab", "= \\mathrm{ab}")), ("bold", right.replace("= ab", "= \\mathbf{ab}"))):
                res, got = self.own_digits(d, name, right, read, let, chars="ab")
                self.assertEqual(sorted(g for g in got if g[-1] != "-"), ["a>a:g", "b>b:g"], (name, got))

    def test_a_maths_italics_upright_glyphs_are_not_italic(self):
        """lib:53c1befd6df2 p231: MathTime's MTMI185 ( against CMR's was "italic lost" (xi against -), 19 style findings
        of ours on a right reading. A maths italic draws its digits, brackets and punctuation upright; its letters and
        \\partial it slants, and a \\mathrm letter for an MTMI letter stays a finding"""
        up = judge.upright_in_maths
        self.assertEqual([up("(", "xi"), up("2", "bxi"), up("&#x5b;", "xi"), up(",", "xi")], ["x", "bx", "x", "x"])
        self.assertEqual([up("x", "xi"), up("&#x2202;", "xi"), up("(", "i"), up("(", "-")], ["xi", "xi", "i", "-"])
        self.assertEqual(judge.finding("(", "(", up("(", "xi"), up("(", "-"), 1), "", "MTMI's ( against CMR's")
        self.assertEqual(judge.finding("(", "(", "xi", "-", 1), "style", "what it was before")
        self.assertEqual(judge.finding("x", "x", up("x", "xi"), up("x", "-"), 1), "style", "\\mathrm{x} for MTMI's x")

    def test_a_formulas_bold_is_set_in_the_pages_own_bold(self):
        """fncom p3: \\boldsymbol{F} in MinionPro-BoldIt beside x in MinionPro-It, a tie of faces that kept CMMI (F, N
        glyph findings); lib:265db6b0a169 p110: displays in SourceSansPro-Semibold and -SemiboldIt, which counted for
        nothing (60 glyph findings in ours). A face counts for its family; the reading's markup chooses the weight"""
        bold = ("\\usepackage{amsmath}" + self.OWN_DIGITS.rstrip("\n") + "\\SetSymbolFont{pd}{bold}{T1}{bch}{b}{n}"
                "\\DeclareSymbolFont{pl}{T1}{bch}{m}{it}\\SetSymbolFont{pl}{bold}{T1}{bch}{b}{it}" + "".join(
                    "\\DeclareMathSymbol{%s}{\\mathalpha}{pl}{`%s}" % (c, c) for c in "abxy") + "\n")
        # the text has a, b and the digits in its regular faces, as a page's text has: a character the page prints in
        # bold alone stays the maths font's (`own_maths_pre` remaps what the regular face draws)
        right = ("Hilbert \\textit{ab} 538 wrote $x + \\boldsymbol{a} + \\boldsymbol{b} = y$ and {\\boldmath $5 + 3 = 8$}"
                 " about rings there")
        with tempfile.TemporaryDirectory(prefix="test-judge-bold-") as d:
            res, got = self.own_digits(d, "right", right, right, bold, chars="abxy")
            self.assertEqual([g for g in got if g[-1] != "-"], [], "two bold letters beside two, and bold digits")
            res, got = self.own_digits(d, "plain", right, right.replace("\\boldsymbol{a}", "a").replace(
                "{\\boldmath $5 + 3 = 8$}", "$5 + 3 = 8$"), bold, chars="abxy")
            self.assertIn("a>a:g", got, "a bold letter read plain")
            self.assertEqual(sorted(g for g in got if g[0] in "538" and g[-1] != "-"), ["3>3:s", "5>5:s", "8>8:s"], got)

    def test_a_page_whose_maths_families_run_out_is_set_without_its_own_faces(self):
        """T1 arxiv.1901.05797 p5: the own faces' symbol fonts and the author's bm took more than TeX's 16 maths families,
        and 3 exact records were NOT_COMPILED. The page is set as before the own faces, and JUDGE1 says so"""
        right = "Hilbert wrote $x_1 + 2y(4 + z) = 35$ and $\\hat{a} + 68 = \\mathbf{7}\\mathsf{9}$ about rings and fields there."
        full = judge.own_maths_pre                   # ten more symbol fonts and two alphabets: 8 were enough to fail
        fill = lambda fams, pre: full(fams, pre) + "".join(
            "\n\\DeclareSymbolFont{inkfill%s}{OML}{cmm}{m}{it}" % c for c in "abcdefghij")
        with tempfile.TemporaryDirectory(prefix="test-judge-families-") as d:
            res, _ = self.own_digits(d, "right", right, right)
            self.assertEqual((res["not_compiled"], res.get("own_faces_off", 0)), (0, 0))
            with mock.patch.object(judge, "own_maths_pre", fill):
                res, got = self.own_digits(d, "full", right, right)
            self.assertEqual((res["not_compiled"], res["own_faces_off"]), (0, 1), got)
            self.assertEqual(len(got), 11, "every digit and parenthesis set and paired")
            with mock.patch.object(judge, "own_maths_pre", fill), mock.patch.object(judge, "SYMBOLS_FULL", "-"), \
                    mock.patch.object(judge, "ALPHABETS_FULL", "-"):
                res, _ = self.own_digits(d, "fault", right, right)
            self.assertEqual(res["not_compiled"], 1, "the fixture has the fault")

    def test_which_lines_take_the_pages_own_digits(self):
        fams = {"MinionPro-Regular": ownfont.FAMILY, "MinionPro-It": ownfont.FAMILY, "Formata-Regular": ownfont.FAMILY + "2",
                "Courier-Std": ownfont.MONO}
        of = lambda *runs: judge.own_maths([(ch, 0, 0, 0, 0, 0, 0, "ABCDEF+" + f, 9) for t, f in runs for ch in t], fams)
        own, both = ownfont.FAMILY, ("digits", "parens")
        self.assertEqual(of(("x1(2)", "MinionPro-Regular")), (own, both + ("upright",)), "its upright x: \\mathrm's")
        # \mathrm from the own regular face where the line's upright letters are in it (outside lib:a5bfafbb1e44 p7:
        # 370 \mathrm{~W} / \mathrm{m}^{2} in CharisSIL, drawn in CMR); not where one is in a maths font's, nor from
        # its italic letters
        self.assertEqual(of(("1", "MinionPro-Regular"), ("Wm", "MinionPro-Regular")), (own, ("digits", "upright")))
        self.assertEqual(of(("1", "MinionPro-Regular"), ("Wm", "MinionPro-Regular"), ("d", "CMR10")),
                         (own, ("digits",)), "an upright letter in CMR on the line: \\mathrm stays LaTeX's")
        self.assertEqual(of(("1", "MinionPro-Regular"), ("x", "MinionPro-It")), (own, ("digits", "letters")))
        self.assertEqual(of(("12", "MinionPro-Regular"), ("()", "MTSY")), (own, ("digits",)))
        self.assertEqual(of(("12", "MinionPro-Regular"), ("()", "MTEX"), ("()", "MinionPro-Regular")), (own, both))
        # a maths font's ( ) beside the own face's are a \\left( \\right): the plain pair is the own face's (outside
        # fncom p4: f(x) in MinionPro, \\left([x]_I\\right) in RMTMI); alone they still keep the maths fonts
        self.assertEqual(of(("f(1)", "MinionPro-Regular"), ("()", "RMTMI")), (own, both + ("upright",)))
        self.assertEqual(of(("[1]", "MinionPro-Regular"), ("[]", "RMTMI")), (own, ("digits", "brackets")))
        self.assertEqual(of(("1", "MinionPro-Regular"), ("()", "RMTMI")), (own, ("digits",)), "the maths font's alone")
        self.assertEqual(of(("f(1)", "MinionPro-Regular"), ("()", "TeX_CM_Maths_Symbols")), (own, ("digits", "upright")),
                         "CM's plain pair beside it: both stay the maths fonts' (lib:a5bfafbb1e44 p8)")
        self.assertEqual(of(("123", "MinionPro-Regular"), ("4", "MinionPro-It")), (own, ("digits",)), "one italic digit")
        self.assertEqual(of(("1998", "MinionPro-Regular"), ("1", "CMR7")), (None, ()), "a maths font's digit")
        self.assertEqual(of(("12", "MinionPro-Regular"), ("34", "MinionPro-It")), (None, ()), "a tie")
        self.assertEqual(of(("12", "MinionPro-It")), (None, ()), "italic digits are no default")
        self.assertEqual(of(("12", "Courier-Std")), (None, ()), "a typewriter's")
        self.assertEqual(of(("12", "Formata-Regular"), ("()", "MinionPro-Regular")), (own + "2", ("digits",)))
        self.assertEqual(of(("abc", "MinionPro-Regular")), (own, ("upright",)), "no digit: \\mathrm alone")
        # brackets and each punctuation mark on their own: fncom p3's commas are MinionPro's, its dots MathTime's
        self.assertEqual(of(("[1,2]", "MinionPro-Regular"), ("...", "RMTMI")), (own, ("digits", "brackets", "comma")))
        self.assertEqual(of(("[x],", "MinionPro-Regular"), (".", "MinionPro-Regular")),
                         (own, ("brackets", "comma", "period", "upright")))
        self.assertEqual(of(("x;", "MinionPro-Regular"), (":", "CMR9")), (own, ("semicolon", "upright")), "CM's colon stays")
        # maths letters: the line's italic letters, by the italic face; one in a maths font and they stay its
        self.assertEqual(of(("xy", "MinionPro-It"), ("Let", "MinionPro-Regular")), (own, ("letters", "upright")))
        self.assertEqual(of(("xy", "MinionPro-It"), ("z", "CMMI10")), (None, ()), "a maths font's letter")
        self.assertEqual(of(("1", "MinionPro-Regular"), ("Wm", "MinionPro-Regular"), ("z", "CMMI10")), (own, ("digits",)),
                         "a maths font's italic letter keeps \\mathrm LaTeX's too")
        self.assertEqual(of(("Let", "MinionPro-Regular")), (own, ("upright",)), "no italic letter: \\mathrm alone")
        # Greek, upright in the regular face, as the page's text gives it: character references (lib:265db6b0a169 p110)
        self.assertEqual(of((["&#x3b1;"], "MinionPro-Regular"), (["&#x393;"], "MinionPro-Regular")), (own, ("greek",)))
        self.assertEqual(of((["&#x3b1;"], "MinionPro-It")), (None, ()), "an italic face's Greek stays the maths font's")
        self.assertEqual(of((["&#x3b1;"], "MinionPro-Regular"), (["&#x3b2;"], "CMMI10")), (None, ()), "CMMI's beside it")

    @unittest.skipUnless(all(map(shutil.which, ("fontforge", "afm2tfm", "pdflatex", "mutool"))), "needs the TeX tools")
    def test_a_formulas_greek_is_set_in_the_pages_own_face(self):
        # `ownfont.greek_face`: the regular own face's program under OML's Greek slots, \inkgreek<k> per line
        src = subprocess.run(["kpsewhich", "SourceSansPro-Regular.otf"], capture_output=True, text=True).stdout.strip()
        if not src:
            self.skipTest("needs SourceSansPro-Regular.otf")
        with tempfile.TemporaryDirectory(prefix="test-judge-owngreek-") as d:
            tag = ownfont.make(src, "", False, os.path.join(d, "own"))
            self.assertTrue(tag)
            path, ename = ownfont.encoding(tag, os.path.dirname(ownfont.TFM[tag]))
            pre = ("\\pdfmapline{+%s %s \" %s ReEncodeFont \" <%s <%s}\n\\DeclareFontFamily{T1}{%s}{}"
                   "\\DeclareFontShape{T1}{%s}{m}{n}{<-> %s}{}" % (tag, tag, ename, path,
                                                                os.path.join(os.path.dirname(ownfont.TFM[tag]), tag + ".pfb"),
                                                                ownfont.FAMILY, ownfont.FAMILY, tag))
            full = pre + "\n" + judge.own_maths_pre({ownfont.FAMILY}, pre)
            self.assertIn("\\inkowngkGammaa", full)
            wd = os.path.join(d, "w")
            os.makedirs(wd)
            ownfont.place(full, wd)
            pdf, err, dropped = judge.compile_lines(["${\\inkgreeka \\alpha + \\Gamma(x)}$ and $\\alpha$"], [10.0], full, wd)
            self.assertEqual((err, dropped), ({}, set()))
            tr = subprocess.run(["mutool", "trace", pdf, "2"], capture_output=True, text=True).stdout   # the line's
        drawn = collections.Counter()                # page: the first draws each font's first glyph
        font = None
        for ln in tr.splitlines():
            m = re.search(r'font="(?:[A-Z]{6}\+)?([^"]+)"', ln)
            font = m[1] if m else font
            for u in re.findall(r'<g unicode="([^"]+)"', ln):
                drawn[u, font == tag + "G" or font == tag] += 1
        self.assertEqual(drawn["Γ", True], 1, drawn)
        self.assertEqual((drawn["α", True], drawn["α", False]), (1, 1), "the group's α the own face's, the other CMMI's")

    def test_a_formulas_mathrm_is_set_in_the_pages_own_face(self):
        # `own_maths_pre`: \inkupright<k> makes \mathrm the regular own face (outside lib:a5bfafbb1e44 p7: \mathrm{W}
        # in CharisSIL, drawn in CMR), in its group only
        src = subprocess.run(["kpsewhich", "SourceSansPro-Regular.otf"], capture_output=True, text=True).stdout.strip()
        if not src:
            self.skipTest("needs SourceSansPro-Regular.otf")
        with tempfile.TemporaryDirectory(prefix="test-judge-ownrm-") as d:
            tag = ownfont.make(src, "", False, os.path.join(d, "own"))
            self.assertTrue(tag)
            path, ename = ownfont.encoding(tag, os.path.dirname(ownfont.TFM[tag]))
            pre = ("\\pdfmapline{+%s %s \" %s ReEncodeFont \" <%s <%s}\n\\DeclareFontFamily{T1}{%s}{}"
                   "\\DeclareFontShape{T1}{%s}{m}{n}{<-> %s}{}" % (tag, tag, ename, path,
                                                                os.path.join(os.path.dirname(ownfont.TFM[tag]), tag + ".pfb"),
                                                                ownfont.FAMILY, ownfont.FAMILY, tag))
            full = pre + "\n" + judge.own_maths_pre({ownfont.FAMILY}, pre)
            wd = os.path.join(d, "w")
            os.makedirs(wd)
            ownfont.place(full, wd)
            pdf, err, dropped = judge.compile_lines(["${\\inkuprighta 370\\,\\mathrm{W}}$ and $\\mathrm{W}$"], [10.0],
                                                    full, wd)
            self.assertEqual((err, dropped), ({}, set()))
            tr = subprocess.run(["mutool", "trace", pdf, "2"], capture_output=True, text=True).stdout
        drawn = collections.Counter()
        font = None
        for ln in tr.splitlines():
            m = re.search(r'font="(?:[A-Z]{6}\+)?([^"]+)"', ln)
            font = m[1] if m else font
            for u in re.findall(r'<g unicode="([^"]+)"', ln):
                drawn[u, font == tag] += 1
        self.assertEqual((drawn["W", True], drawn["W", False]), (1, 1), drawn)

    def test_a_stand_in_page_is_set_with_the_readings_packages(self):
        """the stand-in preamble keeps the reading's own packages (`extra_pre`): 855e33c dropped them, and every pair
        with a package's command was NOT_COMPILED, Undefined control sequence (eqlists 2026-12-12: physics' \\expval on
        arxiv.2107.03771 p17, 141 pairs; \\bm on arxiv.2306.02572 p10-25, 79 pairs)"""
        with tempfile.TemporaryDirectory(prefix="test-judge-standin-pkg-") as d:
            line = "Hilbert wrote about rings and $\\bm{x} + 1$ fields there."
            pre = "\\usepackage{bookman}\n\\usepackage{bm}\n"
            res, out = _accent_case(d, "bm", line, line.replace("$\\bm{x} + 1$", "\\(\\bm{x} + 1\\)"), pre, "glyph",
                                    extra_pre="\\usepackage{bm}")
            out = "\n".join(out)
            self.assertIn("STATUS OK_STANDIN", out)
            self.assertEqual(res["not_compiled"], 0, [ln for ln in out.split("\n") if "Undefined" in ln])

    @staticmethod
    def page_of(d, name, line, pre):
        _accent_case(d, name, line, line, pre)
        return os.path.join(d, name, "page.pdf"), 1

    def test_textsl_on_a_cmsl_page_is_set_in_cmsl(self):
        """a CM page's \\textsl is set in OT1 cmsl at the page's design (CMSL8 at 7 pt -> cmsl8), not T1's cm-super
        SFSL0700, the 7 pt design: board lib:d68e0271bd4d p334 L18, a correct \\textsl{CMel}, C solid 13, M solid 22"""
        with tempfile.TemporaryDirectory(prefix="test-judge-sl-") as d:
            page = "{\\scriptsize \\textsl{CMel OMel MC} and 92 DC $x$}"
            _accent_case(d, "slp", page, "x")
            fam, pre = judge.font_preamble(os.path.join(d, "slp", "page.pdf"), 1)
            self.assertIn(judge.OT1_SL, pre)
            res, out = self.run_case(d, "sl", page, "\\textsl{CMel OMel MC} and 92 DC \\(x\\)")
            self.assertIn("set by pdflatex", out)
            self.assertEqual((res["a_unpaired"], res["b_unpaired"], res["glyph"], res["style"]), (0, 0, 0, 0),
                             [ln for ln in out.split("\n") if ln.startswith("G ") and ln.split()[8] == "1"])

    def test_no_ot1_sl_without_cm_slanted(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-sl-") as d:
            _accent_case(d, "it", "Some \\textit{italic} text here.", "Some italic text here.")
            self.assertNotIn(judge.OT1_SL, judge.font_preamble(os.path.join(d, "it", "page.pdf"), 1)[1])

    def page(self, d, name):
        _accent_case(d, name, "Some \\texttt{typewriter} text.", "Some text.")
        return os.path.join(d, name, "page.pdf"), 1

    def test_fraktur_on_a_cm_page_keeps_cm_maths_letters(self):
        """\\mathfrak (EUFM) and \\mathscr (EUSM) on a CM page are no Euler maths: no eulervm (held-out lib:cf848287cc59
        p282, held-out2 lib:327a74fce1f2 p79); a page in Euler's maths letters (EURM) keeps it"""
        with tempfile.TemporaryDirectory(prefix="test-judge-eu-") as d:
            _accent_case(d, "fr", "Some $\\mathfrak{g} = x + \\mathscr{A}$ text.", "x", "\\usepackage{amssymb}\n"
                         "\\usepackage[mathscr]{euscript}\n")
            fam, pre = judge.font_preamble(os.path.join(d, "fr", "page.pdf"), 1)
            self.assertEqual(fam, "cm")
            self.assertNotIn("eulervm", pre)
            _accent_case(d, "eu", "Some $x + y$ text.", "x", "\\usepackage{eulervm}\n")
            self.assertIn("\\usepackage{eulervm}", judge.font_preamble(os.path.join(d, "eu", "page.pdf"), 1)[1])

    def test_eulers_size_boundaries_are_the_pages(self):
        """eulervm takes zeurm10 from 9 pt; a page that prints EURM10 at 8 pt (amsfonts' ueur.fd, arxiv.1407.4737
        p12) gets its own boundaries; a page in eulervm's own map gets none"""
        old = judge.stext
        f = lambda n, z: '<font name="AB+%s" size="%s"><char c="x" x="1"/>' % (n, z)
        try:
            judge.stext = lambda pdf, pages: f("EURM10", "10.9091") + f("EURM10", "7.9701") + f("EURM7", "5.9776")
            got = judge.euler_sizes("p.pdf", 1)
            self.assertIn("{U}{zeur}{m}{n}{<-6> zeurm5 <6-8> zeurm7 <8-> zeurm10}", got)
            self.assertIn("{U}{zeur}{b}{n}{<-6> zeurb5 <6-8> zeurb7 <8-> zeurb10}", got)
            judge.stext = lambda pdf, pages: f("EURM10", "9.9626") + f("EURM7", "6.9738") + f("EURM5", "4.9813")
            self.assertEqual(judge.euler_sizes("p.pdf", 1), "")
            judge.stext = lambda pdf, pages: f("EURM10", "9.9626") + f("EURM10", "4.9813")   # EURM10 at every size
            self.assertIn("{<-5> zeurm5 <5-> zeurm10}", judge.euler_sizes("p.pdf", 1))
            judge.stext = lambda pdf, pages: f("CMMI10", "7.9701")
            self.assertEqual(judge.euler_sizes("p.pdf", 1), "")
        finally:
            judge.stext = old

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and os.path.exists(judge.INKCMP),
                         "needs " + ", ".join(TOOLS) + " and build/inkcmp")
    def test_an_amsfonts_euler_page_reads_clean(self):
        """euler.sty (amsfonts' ueur.fd, Euler's digits) at 12 pt: scripts at 8 pt in EURM10, digits in EURM10, as on
        arxiv.1407.4737 p12. A right reading flags nothing; without the page's boundaries its scripts flag (eulervm's
        zeurm7), without euler-digits its digits do (roman)"""
        def run(sizes=True, digits=True):
            rs, rd = judge.euler_sizes, judge.EULER_DIGITS
            judge.euler_sizes = rs if sizes else (lambda pdf, page: "")
            judge.EULER_DIGITS = rd if digits else ""
            try:
                with tempfile.TemporaryDirectory(prefix="test-judge-eur-", dir=os.environ.get("TMPDIR")) as d:
                    res, _ = _accent_case(d, "e", "{\\large $a_{k}^{n} + b_{k-2} = 0 + 1$ and $x_{n}$}",
                                          "$a_{k}^{n}+b_{k-2}=0+1$ and $x_{n}$", "\\usepackage{euler}\n", route="glyph")
                return res["glyph"], res["style"]
            finally:
                judge.euler_sizes, judge.EULER_DIGITS = rs, rd
        self.assertEqual(run(), (0, 0))
        self.assertGreaterEqual(run(sizes=False)[0], 3)
        self.assertGreaterEqual(run(digits=False)[1], 2)

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and os.path.exists(judge.INKCMP),
                         "needs " + ", ".join(TOOLS) + " and build/inkcmp")
    def test_a_newtx_libertine_page_of_cm_digits_reads_clean(self):
        """an older newtxmath[libertine] (acmart, eqlists 2107.03771): Libertine maths letters, digits and \\sin in
        OT1 cmr at ot1cmr.fd's own sizes (scripts 7.3 pt, cmr7 at 7). A right reading flags nothing; with today's
        Libertine digits they flag (style on the page, glyph here), with cmr scaled to 7.3 pt as fix-cm does (glyph).
        That newtx had no optical-size symbol metrics (nonewtxmathopt): the reading asks for it before newtxmath loads"""
        page = ("\\usepackage{libertine}\\usepackage[libertine,nonewtxmathopt]{newtxmath}\n"
                "\\DeclareSymbolFont{operators}{OT1}{cmr}{m}{n}\n"
                + "".join("\\DeclareMathSymbol{%d}{\\mathalpha}{operators}{`%d}" % (k, k) for k in range(10))
                + "\n\\DeclareMathSizes{9}{9}{7.3}{5.5}\n")
        line = "$x_{12}^{n} + y_{k2} = 20 + \\sin a_{0b} - 3_{4_{5}} + 2^{2^{2}} + e^{x_{20}} + 7_{3_{0}}$"   # script letters: the page's 7.3 and 5.5 pt
        cm, fx = judge.CM_OPERATORS, judge.CM_OPERATORS

        pres = []

        def run(ops):
            judge.CM_OPERATORS = ops
            try:
                with tempfile.TemporaryDirectory(prefix="test-judge-cmop-", dir=os.environ.get("TMPDIR")) as d:
                    res, _ = _accent_case(d, "c", "{\\fontsize{9}{11}\\selectfont " + line + " and " + line + "}",
                                          line + " and " + line, page, route="glyph")
                    with open(os.path.join(d, "c", "w", "lines.tex")) as fh:
                        pres.append(fh.read().split("\\begin{document}")[0])
                return res["glyph"], res["style"]
            finally:
                judge.CM_OPERATORS = cm
        self.assertEqual(run(cm), (0, 0))
        self.assertIn(judge.NEWTX_NOOPT, pres[0])
        self.assertLess(pres[0].index(judge.NEWTX_NOOPT), pres[0].index("{newtxmath}"), "before newtxmath loads")
        self.assertGreaterEqual(sum(run("")), 3, "Libertine's digits")
        scaled = re.sub(r"\\DeclareFont.*?\{\}(?=\\DeclareSymbolFont)", "", fx).replace("cmrfixed", "cmr")
        self.assertNotIn("DeclareFont", scaled)
        self.assertGreaterEqual(sum(run(scaled)), 3, "cmr at 7.3 pt")

    def test_a_palatino_page_of_latin_maths_letters_is_mathpazos(self):
        """mathpazo takes Latin maths letters from Palladio's italic: a page of those beside maths symbols and no
        PazoMath glyph is still mathpazo's (eqlists 2002.06055 p104); a CMMI letter, or no maths font, says not"""
        k = lambda *fs: collections.Counter({f: 5 for f in fs})
        self.assertTrue(judge.mathpazo_page(k(("URWPalladioL-Ital", "L"), ("MnSymbol10", "O"))))
        self.assertTrue(judge.mathpazo_page(k(("URWPalladioL-Ital", "L"), ("CMSY10", "O"))))
        self.assertFalse(judge.mathpazo_page(k(("URWPalladioL-Ital", "L"), ("CMSY10", "O"), ("CMMI10", "L"))))
        self.assertFalse(judge.mathpazo_page(k(("URWPalladioL-Ital", "L"), ("URWPalladioL-Roma", "L"))),
                         "Palatino text, no maths font")
        self.assertFalse(judge.mathpazo_page(k(("URWPalladioL-Roma", "L"), ("CMSY10", "O"))), "no italic letter")

    def test_a_mathptmx_page_is_set_with_mathptmx(self):
        """maths letters in Times italic, digits in Times, CM only for symbols: mathptmx (held-out2 lib:7d0e122ab412
        p391); Times text with CM maths keeps CM (board 0864 p4), and so does a CM page"""
        ptmx = {("CMMI10", "O"): 18, ("CMR10", "O"): 58, ("CMSY10", "O"): 39, ("NimbusRomNo9L-Regu", "D"): 35,
                ("NimbusRomNo9L-ReguItal", "L"): 160}
        self.assertTrue(judge.mathptmx_page(ptmx))
        self.assertFalse(judge.mathptmx_page({**ptmx, ("CMMI10", "L"): 22}), "a CMMI letter: CM maths")
        self.assertFalse(judge.mathptmx_page({**ptmx, ("CMR10", "D"): 3}), "a CMR digit: CM maths")
        self.assertFalse(judge.mathptmx_page({f: n for f, n in ptmx.items() if f[1] != "L"}), "no italic letter")
        self.assertFalse(judge.mathptmx_page({f: n for f, n in ptmx.items() if not f[0].startswith("CM")}), "no maths")
        with tempfile.TemporaryDirectory(prefix="test-judge-ptmx-") as d:
            line = "Let $x + y = 2$ and \\textit{fields} of $\\alpha_{k}$ here."
            for name, pre, want in (("ptmx", "\\usepackage{mathptmx}\n", True), ("tcm", "\\usepackage{times}\n", False),
                                    ("cm", "", False)):
                _accent_case(d, name, line, "x", pre)
                self.assertEqual(judge.MATHPTMX in judge.font_preamble(os.path.join(d, name, "page.pdf"), 1)[1], want,
                                 name)

    def test_a_txfonts_page_is_set_with_txfonts(self):
        """txfonts's page (txsy, txex) is set with txfonts, not newtxmath (held-out lib:1184a1a2e3b8 p290, a right display
        flagged on its brackets); a newtxmath page keeps newtxmath, an older one's rtxmi included"""
        with tempfile.TemporaryDirectory(prefix="test-judge-tx-") as d:
            line = "Let $x + y = 2$ and $G(P) \\leq \\alpha$ here."
            for name, pkg, want, other in (("tx", "txfonts", "\\usepackage{txfonts}", "\\usepackage{newtxmath}"),
                                           ("ntx", "newtxmath", "\\usepackage{newtxmath}", "\\usepackage{txfonts}")):
                _accent_case(d, name, line, "x", "\\usepackage{times}\\usepackage{%s}\n" % pkg)
                pre = judge.font_preamble(os.path.join(d, name, "page.pdf"), 1)[1]
                self.assertIn(want, pre, name)
                self.assertNotIn(other, pre, name)
        # an older newtx's own rtxmi and rtxr beside its txsys, txexs (board 1805.01788 p3's fonts, which today's
        # newtx no longer names so): newtxmath, never txfonts; txfonts's txsy and txex (held-out p290's): txfonts only
        board = ["LinLibertineT", "LinLibertineI", "ntxsyralt", "rtxmi", "rtxr", "txexs", "txsys"]
        self.assertEqual(judge.maths_packages(board), ["\\usepackage{newtxmath}"])
        self.assertEqual(judge.maths_packages(["NimbusRomNo9L-Regu", "rtxmi", "rtxr", "txex", "txsy"]),
                         ["\\usepackage{txfonts}"])

    def test_no_ot1_tt_without_cmtt(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-tt-") as d:
            _accent_case(d, "rm", "Some plain text here.", "Some plain text here.")
            self.assertNotIn(judge.OT1_TT, judge.font_preamble(os.path.join(d, "rm", "page.pdf"), 1)[1])

    def test_one_route_per_page(self):
        """the route is the page's: a text-only reading goes to pdflatex when a peer reading of the same page has a
        formula line (coordinator, 2026-11-17: the columns of a page are judged by one instrument)"""
        with tempfile.TemporaryDirectory(prefix="test-judge-peers-") as d:
            line = "Hilbert and Noether wrote about rings, fields and their ideals here."
            res, out = self.run_case(d, "alone", line, line)
            self.assertEqual(res.get("setter"), 1)
            lj = os.path.join(d, "alone", "r.lines.json")
            with open(lj) as fh:
                doc = json.load(fh)
            doc["pages"][0]["lines"][0]["text"] = "Hilbert and \\(x\\) wrote about rings, fields and their ideals here."
            peer = os.path.join(d, "peer.lines.json")
            with open(peer, "w") as fh:
                json.dump(doc, fh)
            for name, peers, want in (("withpeer", [peer], "pdflatex"), ("textpeer", [lj], "setter")):
                wd = os.path.join(d, name)
                os.makedirs(wd)
                out = io.StringIO()
                res = judge.judge(os.path.join(d, "alone", "page.pdf"), 1, lj, wd, out=out, peers=peers)
                self.assertIn("set by " + want, out.getvalue(), name)


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class JudgeSmallCapsByGlyphName(unittest.TestCase):
    """Libertine's small capitals are glyphs of the text font's own program (t.sc in LinLibertineT): read plain, they
    are style findings, never glyph findings; read with \\textsc, nothing is flagged (board 1805.01788 p3, 56)."""

    def run_case(self, d, name, read):
        _accent_case(d, name, "Definition 1 (\\textsc{fairness of attention}). A ranking offers this.", read,
                     "\\usepackage{libertine}\n")
        out = io.StringIO()
        res = judge.judge(os.path.join(d, name, "page.pdf"), 1, os.path.join(d, name, "r.lines.json"),
                          os.path.join(d, name, "g"), out=out, route="glyph", setter=False)
        return res, out.getvalue()

    def test_small_caps_read_plain_are_style(self):
        self.assertEqual((judge.glyph_face("t.sc"), judge.glyph_face("q.sc_u.sc"), judge.glyph_face("t"),
                          judge.glyph_face("f_i"), judge.glyph_face("scaron")), ("c", "c", "", "", ""))
        self.assertEqual((judge.face("LinLibertineT", "e.sc"), judge.face("CMCSC10", "e"), judge.face("CMR10")),
                         ("c", "c", "-"))
        with tempfile.TemporaryDirectory(prefix="test-judge-sc-") as d:
            res, out = self.run_case(d, "plain", "Definition 1 (fairness of attention). A ranking offers this.")
            self.assertGreaterEqual(res["style"], 15, out[-800:])
            self.assertEqual(res["glyph"], 0, [ln for ln in out.splitlines() if ln.startswith("G ")
                                               and ln.split()[8] == "1"])
            res, out = self.run_case(d, "sc", "Definition 1 (\\textsc{fairness of attention}). A ranking offers this.")
            self.assertEqual((res["glyph"], res["style"]), (0, 0), out[-800:])

    def test_composite_glyph_pairs_one_letter_per_name_part(self):
        """q.sc_u.sc is one glyph whose ToUnicode reads q (board 1805.01788 p3, Equity): the correct reading pairs
        both letters, and the reading that drops the u leaves the page's u unpaired, never the reverse"""
        self.assertEqual((judge.name_letters("q.sc_u.sc"), judge.name_letters("f_f_i"), judge.name_letters("q.sc"),
                          judge.name_letters("uni0041_uni0042")), ("qu", "ffi", "", ""))
        with tempfile.TemporaryDirectory(prefix="test-judge-qu-") as d:
            page = "Definition 1 (\\textsc{equity of attention}). A ranking offers this."
            got = {}
            for name, read in (("qu", "Definition 1 (\\textsc{equity of attention}). A ranking offers this."),
                               ("q", "Definition 1 (\\textsc{eqity of attention}). A ranking offers this.")):
                _accent_case(d, name, page, read, "\\usepackage{libertine}\n")
                out = io.StringIO()
                res = judge.judge(os.path.join(d, name, "page.pdf"), 1, os.path.join(d, name, "r.lines.json"),
                                  os.path.join(d, name, "g"), out=out, route="glyph", setter=False)
                trace = judge.trace_text(os.path.join(d, name, "page.pdf"), 1, 1)
                self.assertIn('glyph="q.sc_u.sc"', trace)          # the fixture holds the composite
                got[name] = (res["unpaired_A"], res["unpaired_B"])
            self.assertEqual(got, {"qu": (0, 0), "q": (1, 0)}, got)
            # read plain, the composite's u is a small capital on the page's side, like its q
            _accent_case(d, "plain", page, "Definition 1 (equity of attention). A ranking offers this.",
                         "\\usepackage{libertine}\n")
            out = io.StringIO()
            judge.judge(os.path.join(d, "plain", "page.pdf"), 1, os.path.join(d, "plain", "r.lines.json"),
                        os.path.join(d, "plain", "g"), out=out, route="glyph", setter=False)
            qu = [ln.split() for ln in out.getvalue().splitlines() if ln.startswith(("G L0 q ", "G L0 u "))]
            self.assertEqual([(g[2], g[9]) for g in qu], [("q", "c"), ("u", "c")], qu)


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class JudgeCommaUnderABaselineBox(unittest.TestCase):
    """a reading's box that ends at the baseline (board37 1805.01788 p3 L54, ours): the commas' centres lie below
    it, their origins inside; they belong to the line and pair"""

    def test_commas_pair(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-comma-") as d:
            line = "for one-time rankings, and, as any static model, will steadily accumulate"
            _accent_case(d, "c", line, line)
            pdf, lj = os.path.join(d, "c", "page.pdf"), os.path.join(d, "c", "r.lines.json")
            with open(lj) as fh:
                doc = json.load(fh)
            pg = doc["pages"][0]
            k = pg["page_width"] / judge.page_size(pdf, 1)[0]                  # pt -> lines.json px
            base = max(c[2] for c in judge.chars(pdf, 1, 1)[0])               # the baseline, pt
            r = pg["lines"][0]["region"]
            top = r["top_left_y"]
            for n, end in enumerate((int(base * k) + 1, int(base * k))):    # at the baseline, as ours' L54; one
                r["height"] = end - top                                      # reading pixel above it, as its L5
                with open(lj, "w") as fh:
                    json.dump(doc, fh)
                commas = [c for c in judge.chars(pdf, 1, 1)[0] if c[0] == ","]
                self.assertEqual(len(commas), 3)
                self.assertTrue(all((c[4] + c[6]) / 2 * k > end for c in commas))         # centres below the box
                out = io.StringIO()
                res = judge.judge(pdf, 1, lj, os.path.join(d, "c", "g%d" % n), out=out, route="glyph", setter=False)
                self.assertEqual((res["unpaired_A"], res["unpaired_B"]), (0, 0), (end, out.getvalue()[-600:]))


class SetterSuperscriptsAndLigatureNames(unittest.TestCase):
    """the setter reads a footnote marker written as maths as a text superscript, at the page's own scale and rise,
    and a ligature named by its letters (f_i) as a ligature (board lib:69bc5c71b881 p16, CircularStd)"""

    def test_units(self):
        from inkdrill import setter
        self.assertEqual([setter.lig_of(n) for n in ("fi", "f_i", "f_f_i", "f_l", "f", "q.sc_u.sc")],
                         ["fi", "fi", "ffi", "fl", None, None])
        # one TeX does not make, as Minion Pro names it (held-out lib:1ad7028d4990 p312): set where the page set it,
        # never for its first letter
        self.assertEqual([setter.lig_of(n) for n in ("f_t", "f_b", "f_h", "f_f_t", "T_h", "f_1", "uni0066_uni0074")],
                         ["ft", "fb", "fh", "fft", "Th", None, None])
        self.assertEqual(setter.supered("systems. ${}^{30}  $ Next"), "systems. \\textsuperscript{30} Next")
        self.assertEqual(setter.supered("risk. \\({ }^{31}\\) S"), "risk. \\textsuperscript{31} S")
        self.assertTrue(setter.text_line("a ${}^{3}$ b") and not setter.text_line("a $x^{2}$ b"))
        self.assertEqual(setter.faced(setter.supered("x ${}^{3}$")), [("", "x "), ("s", "3")])
        body = [("x", "x", 10.0 * n, 700.0, "F", (10.0, 0, 0, 10.0)) for n in range(10)]
        sup = [("3", "three", 101.0, 703.5, "F", (7.0, 0, 0, 7.0))]
        self.assertEqual(setter.sup_metrics(body + sup), (0.7, 0.35))
        sc, rise = setter.sup_metrics(body + [("3", "three", 101.0, 704.0, "F", (6.0, 0, 0, 6.0))])
        self.assertAlmostEqual(sc, 0.6) and self.assertAlmostEqual(rise, 0.4)
        self.assertEqual(setter.sup_metrics(body), (0.7, 0.35))                     # none on the page


class SetterFakedSmallCaps(unittest.TestCase):
    """caps_scale reads the page's faked small capitals (psnfss: the capitals at 0.8) from capitals on the baseline
    of larger glyphs beside them, and nothing from a raised one (a superscript) or a page with none"""

    def test_units(self):
        from inkdrill import setter
        big = [("A", "A", 100.0, 700.0, "F", (10.91, 0, 0, 10.91))]
        caps = [(ch, ch, 108.0 + 7 * n, 700.0, "F", (8.73, 0, 0, 8.73)) for n, ch in enumerate("GREE")]
        self.assertAlmostEqual(setter.caps_scale(big + caps), 8.73 / 10.91)       # 2311.09533 p10's AGREE
        raised = [(ch, ch, 108.0 + 7 * n, 703.5, "F", (8.73, 0, 0, 8.73)) for n, ch in enumerate("GREE")]
        self.assertIsNone(setter.caps_scale(big + raised))
        self.assertIsNone(setter.caps_scale(big))
        low = [(ch, ch, 108.0 + 7 * n, 700.0, "F", (8.73, 0, 0, 8.73)) for n, ch in enumerate("gree")]
        self.assertIsNone(setter.caps_scale(big + low), "only capitals are small capitals")


@unittest.skipUnless(shutil.which("kpsewhich"), "needs kpsewhich")
class SetterStandIn(unittest.TestCase):
    """a glyph the setter took from the TeX tree is a stand-in only when that program is another design than the
    page's font; the page's own program, another face of it, and the TeX copy of the same font are not"""

    def test_units(self):
        from inkdrill import setter
        self.assertTrue(setter.stand_in("ABCDEF+CircularStd-Book", "NimbusSanL-Regu"))   # LAST_RESORT
        self.assertTrue(setter.stand_in("YPVIVP+Times-Roman", "NimbusRomNo9L-Regu"))     # Adobe's design, URW's
        self.assertFalse(setter.stand_in("QJWKRX+NimbusRomNo9L-ReguItal", "NimbusRomNo9L-ReguItal"))
        self.assertFalse(setter.stand_in("ABCDEF+CircularStd-Book", "CircularStd-Book"))
        self.assertFalse(setter.stand_in("ABCDEF+CircularStd-Bold", "CircularStd-Book"), "a stripped face")
        res = collections.Counter()
        self.assertEqual(judge.count(res, "’", "’", "-", "-", "CircularStd-Book", True, 0.0, True), "-")
        self.assertEqual((res["unmeasurable"], res["stand_in"], res["glyph"]), (1, 1, 0))
        self.assertEqual(judge.count(res, "’", "’", "-", "-", "CircularStd-Book", True, 0.0), "g")


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class JudgeSetterFallbackFound(unittest.TestCase):
    """a letter the page's subset lacks comes from the TeX tree's program, and the judge finds that program by its
    own FontName: utmr8a.pfb holds NimbusRomNo9L-Regu (lib:88d76967110e p170 L54, two F's "no font holds the
    glyph", each counted unpaired on both sides)"""

    def test_fallback_in_times_is_judged(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-fb-") as d:
            page = "Some rings Eig here."                       # no F in the page's Times subset
            res, out = _accent_case(d, "fb", page, "Some rings Fig here.", "\\usepackage{times}\n", route="glyph")
            self.assertEqual(res.get("setter"), 1, "\n".join(out)[:300])
            self.assertFalse([ln for ln in out if ln.startswith("O ")])
            self.assertEqual((res["no_outline"], res["a_unpaired"], res["b_unpaired"]), (0, 0, 0))
            self.assertGreaterEqual(res["glyph"], 1, "the F, judged against the page's E")
            self.assertNotIn("stand_in", res, "NimbusRomNo9L-Regu is the page's own font's TeX copy")


class SetterSansAndSlantFaces(unittest.TestCase):
    """\\textsf and \\textsl are faces to the setter, not letters: held-out lib:2d00cd5eafc2 p195, a Helvetica page
    whose reading writes \\textsf 40 times, set "\\textsf" as glyphs (280 B glyphs unpaired, 704 glyph findings)"""

    def test_units(self):
        from inkdrill import setter
        self.assertEqual(setter.faced("\\textsf{7.6 Axis} 169"), [("f", "7.6 Axis"), ("", " 169")])
        self.assertEqual(setter.faced("\\textsl{CMel}"), [("i", "CMel")])
        self.assertEqual(setter.faced("\\textbf{\\textsf{a}}"), [("fb", "a")])
        self.assertTrue(setter.SANS.search("NimbusSanL-Regu") and setter.SANS.search("Helvetica-Bold"))
        self.assertFalse(setter.SANS.search("NimbusRomNo9L-Regu") or setter.SANS.search("Times-Roman"))

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_textsf_on_a_sans_page(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-sf-") as d:
            pre = "\\usepackage{helvet}\\renewcommand{\\familydefault}{\\sfdefault}\n"
            res, out = _accent_case(d, "sf", "Spatial Axis Orientation", "\\textsf{Spatial Axis Orientation}", pre,
                                    route="glyph")
            self.assertEqual(res.get("setter"), 1, "\n".join(out)[:300])
            self.assertEqual((res["glyph"], res["a_unpaired"], res["b_unpaired"]), (0, 0, 0), "\n".join(out)[:600])


class SubstitutedFaces(unittest.TestCase):
    """faces with no TeX twin are unmeasurable; URW Gothic's lines are set in its own program (pag)"""

    def test_units(self):
        for f in ("ABCDEF+TimesNewRomanPSMT", "TimesNewRomanPS-BoldMT", "TimesTen-Roman", "QuadraatSans-Regular"):
            self.assertTrue(judge.unsettable(f), f)
        for f in ("Times-Roman", "NimbusRomNo9L-Regu", "URWGothicL-Book", "TimesNR-Bold"):
            self.assertFalse(judge.unsettable(f), f)
        self.assertEqual(judge.line_family(["URWGothicL-Book3"] * 3 + ["NimbusRomNo9L-Regu"], "times"), "pag")
        self.assertIsNone(judge.line_family(["NimbusRomNo9L-Regu"] * 3 + ["URWGothicL-Book3"], "times"))

    def test_a_formulas_letters_set_its_text(self):
        # eqlists unplaced arxiv.2605.30882v1 p8: a display's CMR digits outvoted its \text{pred} in Times, the line
        # went to cmr and its 4 letters were flagged
        fs = ["ABCDEF+CMR10"] * 5 + ["CMMI10"] * 4 + ["NimbusRomNo9L-Regu"] * 4
        self.assertIsNone(judge.line_family(fs, "times", ["CMMI10"] * 4 + ["NimbusRomNo9L-Regu"] * 4))
        self.assertEqual(judge.line_family(fs, "times"), "cmr", "a text line's every glyph votes")
        # an operator name in CMR is letters and keeps its vote (held-out DKT05 p4: tanh in CMR9)
        self.assertEqual(judge.line_family(["CMR9"] * 4 + ["NimbusRomNo9L-Regu"] * 3, "times", ["CMR9"] * 4), "cmr")
        gs = [("2", 0, 0, 0, 0, 0, 0, "CMR10", 10)] * 5 + [("p", 0, 0, 0, 0, 0, 0, "NimbusRomNo9L-Regu", 7)] * 4
        fs, fl = judge.line_voters(gs, True)
        self.assertIsNone(judge.line_family(fs, "times", fl))
        self.assertEqual(judge.line_voters(gs, False), (["CMR10"] * 5 + ["NimbusRomNo9L-Regu"] * 4, None))
        # no text-face letter: every glyph votes, as before
        self.assertEqual(judge.line_family(["CMR10"] * 5 + ["CMMI10"] * 3, "times", ["CMMI10"] * 3), "cmr")


class InklessPageGlyphs(unittest.TestCase):
    """a page character drawn by a space glyph is no page glyph: lib:88d76967110e p170 L7 draws code 32 of a CFF
    Times-Roman (no outline) under ActualText U+00AD, and mutool's text gives the soft hyphen there"""

    def test_units(self):
        c = lambda ch, x: (ch, x, 615.1801, x, 614.0, x + 2.5, 614.2, "YPVIVP+Times-Roman", 10.0)
        g = lambda ch, name, x: (ch, name, x, 615.1801, "YPVIVP+Times-Roman", (10.0, 0, 0, 10.0))
        cs = [c("&#xad;", 62.0), c("s", 62.0 + 2.5), c("&#xad;", 80.0)]
        tr = [g(" ", "space", 62.0), g("s", "s", 64.5), g("-", "hyphen", 80.0)]
        self.assertEqual([x[0] for x in judge.inkless(cs, tr)], ["s", "&#xad;"],
                         "the space glyph's character goes; a soft hyphen drawn as a hyphen stays")
        self.assertEqual(judge.inkless(cs[:1], [g("x", "space", 62.0)]), cs[:1], "a space name drawing a letter")


class LegacyLibertineSizes(unittest.TestCase):
    """legacy_sizes: an older newtxmath[libertine] page's script sizes from its designs, declared for its maths lines'
    size (eqlists T1 arxiv.2006.07859 p1, 1705.09391 p14, 1709.03544 p3: LinLibertineI7 at 7.273 bp in 8.966 bp
    maths, set at today's 6.58 and flagged)"""

    @staticmethod
    def g(font, size, x):
        return ("M", x, 100.0, x, 92.0, x + 6.0, 100.0, "ABCDEF+" + font, size)

    def page(self, script="LinLibertineI7", body="LinLibertineI"):
        return ([self.g("LinLibertineT", 8.049, 10.0 * k) for k in range(40)]
                + [self.g(body, 8.966, 10.0 * k) for k in range(11)] + [self.g(script, 7.273, 500.0 + k) for k in (0, 9)])

    def test_two_script_letters_declare_the_scripts_for_the_maths_size(self):
        ac = self.page()
        self.assertEqual(judge.math_sizes(ac), "", "too few to vote: nothing declared before")
        self.assertEqual(judge.legacy_sizes(ac, ""), "\\DeclareMathSizes{9.0000}{9.0000}{7.3}{5.48}")

    def test_its_5_design_is_the_scriptscript(self):
        ac = self.page() + [self.g("LinLibertineI5", 5.479, 600.0)]
        self.assertEqual(judge.legacy_sizes(ac, ""), "\\DeclareMathSizes{9.0000}{9.0000}{7.3}{5.5}")

    def test_todays_newtxmath_and_a_declared_size_are_left(self):
        self.assertEqual(judge.legacy_sizes(self.page("LibertineMathMI7", "LibertineMathMI"), ""), "")
        self.assertEqual(judge.legacy_sizes(self.page(script="LinLibertineI"), ""), "", "no 7 pt design")
        self.assertEqual(judge.legacy_sizes(self.page(), "\\DeclareMathSizes{9.0000}{9.0000}{7}{5}"), "")


class TextSizeStep(unittest.TestCase):
    """resized: a text line's page glyph a size step from the size the judge set the line at is compared at its own
    size; a script's size, a rendered glyph the reading set at another size, or a rounding are not"""

    def test_units(self):
        self.assertTrue(judge.resized(8.5, 8.0, 8.0))           # lib:69bc5c71b881 p16's folio
        self.assertTrue(judge.resized(9.0, 10.0, 10.0))         # \small, the edge
        self.assertFalse(judge.resized(7.0, 10.0, 10.0))        # a superscript the reading lost
        self.assertFalse(judge.resized(8.0, 10.0, 10.0))        # a small capital the reading lost
        self.assertFalse(judge.resized(10.1, 10.0, 10.0))       # within pdflatex's snap
        self.assertFalse(judge.resized(8.5, 7.0, 8.0))          # the reading set this glyph at a size of its own
        self.assertFalse(judge.resized(8.5, 0.0, 8.0))

    def test_a_stand_in_face_takes_a_smaller_step(self):
        """lib:1d64dbbf9e45 p4: a TimesNewRoman,Bold H at 9.86 pt, set at 9.96 in the stand-in, a glyph finding 1 % off
        beside 3481 right pairs of its page; in a face TeX has, a 1.3 % step stays the reading's (lib:5eaca668d00e p12,
        CMR12 at 7.06 pt). 12 % stays a finding in either"""
        self.assertTrue(judge.resized(9.859, 9.963, 9.963, standin=True))
        self.assertFalse(judge.resized(9.859, 9.963, 9.963))
        self.assertFalse(judge.resized(7.064, 6.974, 6.974))
        self.assertFalse(judge.resized(9.94, 9.963, 9.963, standin=True), "a rounding")
        self.assertFalse(judge.resized(11.16, 9.963, 9.963, standin=True), "12 %: the reading's size")

    def test_a_whole_word_may_be_larger(self):
        self.assertTrue(judge.resized(20.24, 14.99, 14.99, True))      # lib:a66626da9d06 p197's numbers
        self.assertFalse(judge.resized(20.24, 14.99, 14.99))            # letters of a word of two sizes
        self.assertFalse(judge.resized(8.0, 10.0, 10.0, True))          # a word of lost small capitals
        self.assertFalse(judge.resized(16.0, 10.0, 10.0, True))         # beyond SIZE_UP
        self.assertFalse(judge.resized(20.24, 20.24, 14.99, True))      # the reading set it at a size of its own
        self.assertFalse(judge.resized(15.1, 14.99, 14.99, True))       # within pdflatex's snap

    def test_whole_words(self):
        def word(text, x, y=100.0, sizes=None):
            out = []
            for k, ch in enumerate(text):
                z = (sizes or [10.0] * len(text))[k]
                out.append((ch, x, y, x, y - 0.7 * z, x + 0.5 * z, y, "F", z))
                x += 0.5 * z
            return out

        def take(cs):
            ids = judge.whole_words(cs)
            return "".join(c[0] for c in cs if id(c) in ids)
        self.assertEqual(take(word("row", 0) + word("607", 30, 98.9, [13.5] * 3)), "row607")
        self.assertEqual(take(word("row", 0) + word("607", 17.3, 98.9, [13.5] * 3)), "row607", "the smaller size's space")
        self.assertEqual(take(word("THE", 0, sizes=[10, 8, 8]) + word("end", 40)), "end", "faked small capitals")
        self.assertEqual(take(word("gone", 0) + word("2", 20, 96.4, [7.0])), "", "a word with its raised mark")
        self.assertEqual(take(word("gone", 0) + word("2", 23, 96.4, [7.0])), "gone2", "a mark that stands alone")
        self.assertEqual(take(word("go", 0) + word("ne", 10, 97.0)), "", "one size on two baselines")
        self.assertEqual(judge.whole_words([]), set())


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class JudgeSmallCapsAndSizeStep(unittest.TestCase):
    """end to end on the setter route, in Times: a reading's \\textsc on a page of psnfss's faked small caps pairs
    without a finding (2311.09533v3 p10 L4, 4 glyph findings in ours), and a text line holding a size step no reading
    can state (lib:69bc5c71b881 p16 L90, the folio at 8.5 pt in an 8 pt footer) has none either"""

    def test_textsc_on_faked_small_caps(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-sc-") as d:
            page = "The \\textsc{Agree} rings and fields here."
            times = "\\usepackage{times}\n"
            res, out = _accent_case(d, "sc", page, page, times, route="glyph")
            self.assertEqual(res.get("setter"), 1, "\n".join(out)[:300])
            self.assertEqual((res["a_unpaired"], res["b_unpaired"], res["glyph"]), (0, 0, 0),
                             [ln for ln in out if ln.startswith(("G ", "U ")) and (ln.split()[8:9] == ["1"] or ln[0] == "U")])
            rp, out = _accent_case(d, "plain", page, "The Agree rings and fields here.", times, route="glyph")
            self.assertEqual(rp.get("setter"), 1)
            self.assertGreaterEqual(rp["glyph"], 4, "read without the small caps, g r e e are other glyphs")

    def test_size_step_in_a_text_line(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-step-") as d:
            page = "{\\fontsize{8}{10}\\selectfont Superhot Rock Energy hours {\\fontsize{8.5}{10}\\selectfont 1696}}"
            res, out = _accent_case(d, "step", page, "Superhot Rock Energy hours 1696", "\\usepackage{times}\n",
                                    route="glyph")
            self.assertEqual(res.get("setter"), 1, "\n".join(out)[:300])
            self.assertEqual(res["resized"], 4, "the four digits")
            self.assertEqual((res["a_unpaired"], res["b_unpaired"], res["glyph"]), (0, 0, 0),
                             [ln for ln in out if ln.startswith("G ") and ln.split()[8] == "1"])

    ROW = ("{\\fontsize{10}{12}\\selectfont mehrere Werte {\\fontsize{13.5}{14}\\selectfont 60733 82396} "
           "$a+b$ rund 66 mehr}")

    def row(self, d, name, text):
        res, out = _accent_case(d, name, self.ROW, text, "\\usepackage{times}\n", route="glyph")
        return res, [ln.split()[2:4] for ln in out if ln.startswith("G ") and ln.split()[8] == "1" and ln.split()[-1] == "g"]

    def test_a_row_in_two_sizes(self):
        """a table row's numbers a third larger than its words, and maths in it (lib:a66626da9d06 p197)"""
        with tempfile.TemporaryDirectory(prefix="test-judge-row-") as d:
            res, found = self.row(d, "right", "mehrere Werte 60733 82396 $a+b$ rund 66 mehr")
            self.assertEqual((res["a_unpaired"], res["b_unpaired"], found, res["resized"]), (0, 0, [], 10))
            for name, text in (("digit", "mehrere Werte 60738 82396 $a+b$ rund 66 mehr"),
                               ("letter", "mehrcre Werte 60733 82396 $a+b$ rund 66 mehr")):
                res, found = self.row(d, name, text)
                self.assertEqual(res["a_unpaired"] + res["b_unpaired"] + len(found), 1, (name, found))

    def test_a_larger_maths_letter_stays_a_finding(self):
        """beside text of one size: only a text word may be larger, a formula's letter is the reading's to state"""
        with tempfile.TemporaryDirectory(prefix="test-judge-row-") as d:
            page = "mehrere Werte {\\fontsize{13.5}{14}\\selectfont $b$} rund 66 mehr"
            res, out = _accent_case(d, "maths", page, "mehrere Werte $b$ rund 66 mehr", "\\usepackage{times}\n",
                                    route="glyph")
            self.assertEqual((res["glyph"], res.get("resized", 0)), (1, 0), "\n".join(out)[:300])


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class JudgeUnmappedFamilySetter(unittest.TestCase):
    """a page in a family FAMILIES has no entry for is set by the setter from its own program, its footnote marker
    included, instead of being left unjudged (board lib:69bc5c71b881 p16: STATUS FONT_UNMAPPED in both columns)"""

    def test_charter_page_is_judged(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-unmapped-") as d:
            _accent_case(d, "u", "Fine fluffy waffles\\textsuperscript{3} are offered here.",
                         "Fine fluffy waffles${}^{3}$ are offered here.", "\\usepackage{charter}\n")
            pdf = os.path.join(d, "u", "page.pdf")
            self.assertEqual(judge.font_preamble(pdf, 1)[0], "unmapped")
            out = io.StringIO()
            res = judge.judge(pdf, 1, os.path.join(d, "u", "r.lines.json"), os.path.join(d, "u", "g"), out=out,
                              route="glyph")
            text = out.getvalue()
            self.assertIn("set by setter", text)
            self.assertIn("STATUS OK", text)
            self.assertEqual((res["unpaired_A"], res["unpaired_B"], res["glyph"]), (0, 0, 0), text[-900:])


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class JudgeKpfonts(unittest.TestCase):
    def test_a_kpfonts_page_is_set_in_kpfonts(self):
        # audit A17 (2027-01-01, 136ffa025d24 p62): no FAMILIES entry set Kp-Regular, so a right reading was set in the
        # Computer Modern stand-in and its letters' shapes counted as findings. A planted letter, sign or relation is
        # one finding each, over none
        if not subprocess.run(["kpsewhich", "kpfonts.sty"], capture_output=True, text=True).stdout.strip():
            self.skipTest("no kpfonts")
        text = "Let the two functions be given on the interval and suppose that both are bounded there."
        show = "\\[ f(x) + g(y) = \\sum_{n=1}^{N} a_n x^n - \\alpha \\leq \\Gamma(z) \\]"
        with tempfile.TemporaryDirectory(prefix="test-judge-kpfonts-", dir=os.environ.get("TMPDIR")) as d:
            with open(os.path.join(d, "p.tex"), "w") as fh:
                fh.write("\\documentclass{article}\\usepackage[T1]{fontenc}\\usepackage{kpfonts}\\usepackage[a4paper,"
                         "margin=25mm]{geometry}\\pagestyle{empty}\\begin{document}\\noindent %s\n%s\n\\end{document}\n" % (text, show))
            subprocess.run(["pdflatex", "-interaction=batchmode", "p.tex"], cwd=d, stdout=subprocess.DEVNULL, check=True)

            def findings(a, b):
                lines = [{"id": str(i), "type": t, "text": x, "region": {"top_left_x": 110, "top_left_y": y, "width": 780,
                                                                          "height": h}}
                         for i, (t, x, y, h) in enumerate((("text", a, 124, 20), ("math", b, 148, 64)))]
                with open(os.path.join(d, "r.lines.json"), "w") as fh:
                    json.dump({"pages": [{"page": 1, "page_width": 1000, "page_height": 1414, "lines": lines}]}, fh)
                out = io.StringIO()
                judge.judge(os.path.join(d, "p.pdf"), 1, os.path.join(d, "r.lines.json"), os.path.join(d, "w"), out=out, route="glyph")
                m = re.search(r"^JUDGE1 .*$", out.getvalue(), re.M)[0]
                self.assertEqual(re.search(r" unpaired_A (\d+) unpaired_B (\d+)", m).groups(), ("0", "0"))
                return int(re.search(r" flagged (\d+)", m)[1]), re.search(r"^STATUS (.*)$", out.getvalue(), re.M)[1]
            self.assertEqual(findings(text, show), (0, "OK"))
            for a, b in ((text.replace("bounded", "baunded"), show), (text, show.replace("- ", "+ ")),
                         (text, show.replace("\\leq", "\\geq")), (text, show.replace("x^n", "y^n"))):
                self.assertEqual(findings(a, b)[0], 1, (a, b))


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class JudgeScanRoute(unittest.TestCase):
    """--route scan (inkdrill/scanjudge.py): a page judged by its ink alone"""
    LINE = "Wenn also die Koefficienten gegeben sind, so findet man leicht die Wurzeln der Gleichung."

    def run_scan(self, d, name, read, typ="text"):
        _accent_case(d, name, self.LINE, read, typ=typ)                # the fixture (its own glyph-route run included)
        real = (judge.chars, judge.trace)

        page = os.path.join(d, name, "page.pdf")

        def refuse(real_f):
            def f(pdf, *a, **k):                                 # G1: the PAGE's text layer is never read; the
                if os.path.abspath(pdf) == os.path.abspath(page):  # reading's own snippet is (`char_boxes`)
                    raise AssertionError("the scan route read the text layer")
                return real_f(pdf, *a, **k)
            return f
        judge.chars, judge.trace = refuse(real[0]), refuse(real[1])
        try:
            out = io.StringIO()
            res = judge.judge(os.path.join(d, name, "page.pdf"), 1, os.path.join(d, name, "r.lines.json"),
                              os.path.join(d, name, "g"), out=out, route="scan")
        finally:
            judge.chars, judge.trace = real
        return res, out.getvalue()

    def residual(self, text):
        return float(re.search(r"^SCAN1 .* residual (\S+)$", text, re.M)[1])

    def test_shapes_join_the_residual_only_where_the_swap_guard_trips(self):
        # board lib:17bb8765932c p30: an Antiqua CM fits for neither t nor n; there two garbage readings scored below
        # a readable one until the page's own shapes joined the residual (coordinator, 2026-12-01, B)
        with tempfile.TemporaryDirectory(prefix="test-judge-scan-shape-") as d:
            _, cm = self.run_scan(d, "cm", self.LINE)
            s1 = re.search(r"^SCAN1 .*$", cm, re.M)[0]
            self.assertIn("shape_rate NA", s1)
            _, other = self.run_scan(d, "other", "Wenn also die gegeben sind, so findet man die Wurzeln.")
            fit = lambda t: re.search(r" page_fit (\S+)", t)[1]
            self.assertEqual(fit(cm), fit(other), "the page decides, not the reading (lib:bd92b1f3ff42 p196)")
            self.assertLess(float(fit(cm)), scanjudge.SWAP_FIT_MAX)
            self.assertNotIn("SHAPE_IN_RESIDUAL", cm)
            keep = scanjudge.SWAP_FIT_MAX
            scanjudge.SWAP_FIT_MAX = -1.0                    # the guard trips on every page
            try:
                _, off = self.run_scan(d, "off", self.LINE)
            finally:
                scanjudge.SWAP_FIT_MAX = keep
            s2 = re.search(r"^SCAN1 .*$", off, re.M)[0]
            rate = int(re.search(r" shape (\d+)", s2)[1]) / int(re.search(r" shape_labelled (\d+)", s2)[1])
            self.assertAlmostEqual(float(re.search(r" shape_rate (\S+)", s2)[1]), rate, places=5)
            self.assertAlmostEqual(self.residual(off) - self.residual(cm), rate, places=5)

    def test_a_sign_or_letter_for_another_is_charged(self):
        # ledger A20 (2027-01-01): a minus for an equals sign, a plus for a minus and the like have neither missing nor
        # invented ink, and the same number of holes (`cellshape.py`). The right reading costs no finding
        right = "\\[ a_1 x + b_2 y - c = f(x) - 5 k + \\alpha z - u_3 \\leq w + 2 v e \\]"
        wrong = {"= as -": ("c =", "c -"), "- as =": ("y -", "y ="), "- as +": ("y -", "y +"), "+ as -": ("x +", "x -"),
                 "+ as =": ("x +", "x ="), "leq as geq": ("\\leq", "\\geq"), "x as B": ("1 x", "1 B"),
                 "k as h": ("k", "h"), "5 as 3": ("5", "3"), "index 2 as 7": ("b_2", "b_7"), "alpha as nu": ("\\alpha", "\\nu")}
        text = "Let the two functions be given on the interval and suppose that both are bounded there."
        with tempfile.TemporaryDirectory(prefix="test-judge-scan-cell-", dir=os.environ.get("TMPDIR")) as d:
            with open(os.path.join(d, "p.tex"), "w") as fh:
                fh.write("\\documentclass[11pt]{article}\\usepackage[a4paper,margin=28mm]{geometry}\\pagestyle{empty}"
                         "\\begin{document}\\noindent %s\n%s\n\\end{document}\n" % (text, right))
            subprocess.run(["pdflatex", "-interaction=batchmode", "p.tex"], cwd=d, stdout=subprocess.DEVNULL, check=True)

            def cells(display):
                lines = [{"id": str(i), "type": t, "text": x, "region": {"top_left_x": 120, "top_left_y": y, "width": 740,
                                                                         "height": h}}
                         for i, (t, x, y, h) in enumerate((("text", text, 134, 26), ("math", display, 166, 40)))]
                with open(os.path.join(d, "r.lines.json"), "w") as fh:
                    json.dump({"pages": [{"page": 1, "page_width": 1000, "page_height": 1414, "lines": lines}]}, fh)
                out = io.StringIO()
                judge.judge(os.path.join(d, "p.pdf"), 1, os.path.join(d, "r.lines.json"), os.path.join(d, "w"), out=out,
                            route="scan")
                found = re.findall(r"^S L1 (?:cell|invented|holes|swap) .*$", out.getvalue(), re.M)
                return found, self.residual(out.getvalue())
            clean, base = cells(right)
            self.assertEqual([f for f in clean if " cell " in f], [])
            for name, (a, b) in wrong.items():
                self.assertEqual(right.count(a), 1, name)
                with self.subTest(name):
                    found, res = cells(right.replace(a, b))
                    self.assertGreater(len(found), len(clean))
                    self.assertGreater(res, base)

    def test_an_e_with_a_pale_bar_read_as_c_is_charged(self):
        # coordinator, 2027-01-01: a scan's thin strokes are paper at the cut of 128, and an e without its bar is a c there.
        # At the lightest cut the bar closes the e's ring (`cellshape.RING_MARGIN`). The page: blurred, as a scan is
        right = "\\[ a_1 x + e y - c = f(x) - 5 k + e \\]"
        with tempfile.TemporaryDirectory(prefix="test-judge-scan-pale-", dir=os.environ.get("TMPDIR")) as d:
            run = lambda *a: subprocess.run(a, cwd=d, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            text = "Let the two functions be given on the interval and suppose that both are bounded there."
            with open(os.path.join(d, "p.tex"), "w") as fh:
                fh.write("\\documentclass[10pt]{article}\\usepackage[a4paper,margin=28mm]{geometry}\\pagestyle{empty}"
                         "\\begin{document}\\noindent %s\n%s\n%s\n\\end{document}\n" % (text, right, text))
            run("pdflatex", "-interaction=batchmode", "p.tex")
            run("mutool", "draw", "-r", "300", "-c", "gray", "-o", "p.pgm", "p.pdf", "1")
            run("magick", "p.pgm", "-blur", "0x1.1", "-density", "300", "-units", "PixelsPerInch", "s.pdf")

            def found(display):
                lines = [{"id": str(i), "type": t, "text": x, "region": {"top_left_x": 120, "top_left_y": y, "width": 760,
                                                                         "height": h}}
                         for i, (t, x, y, h) in enumerate((("text", text, 134, 24), ("math", display, 162, 32),
                                                           ("text", text, 198, 24)))]
                with open(os.path.join(d, "r.lines.json"), "w") as fh:
                    json.dump({"pages": [{"page": 1, "page_width": 1000, "page_height": 1414, "lines": lines}]}, fh)
                out = io.StringIO()
                judge.judge(os.path.join(d, "s.pdf"), 1, os.path.join(d, "r.lines.json"), os.path.join(d, "w"), out=out,
                            route="scan")
                return {w[0]: w[1:2] + w[7:] for w in weighed[-1] if w[0] in "ec"}, out.getvalue()
            weighed, real = [], cellshape.weigh

            def weigh(*a):
                weighed.append(real(*a))
                return weighed[-1]
            cellshape.weigh = weigh
            self.addCleanup(setattr, cellshape, "weigh", real)
            right_, out = found(right)
            self.assertEqual({c: w[1] for c, w in right_.items()}, {"e": False, "c": False}, "the holes are the characters'")
            self.assertNotIn(" cell ", out)
            self.assertEqual(found("\\[ a_1 x + c y - k = f(x) - 5 k + e \\]")[0]["c"], ("e", True))
        cell = lambda c, other, own, best, ring: (c, other, (0, 0, 9, 9), [], own, best, False, ring)
        rest = [cell("x", "k", 5, 60, False)] * 9
        self.assertEqual([f[:2] for f in cellshape.findings(rest + [cell("c", "e", 23, 20, True)])], [("c", "e")])
        self.assertEqual(cellshape.findings(rest + [cell("c", "e", 23, 20, False)]), [], "near shapes alone are no evidence")
        self.assertEqual(cellshape.findings(rest + [cell("c", "e", 18, 20, True)]), [], "the ink is nearer to the set one")

    def test_rows_of_a_display_farther_apart_than_tex_sets_them(self):
        self.spaced_rows(False)

    def test_a_superfluous_sign_on_ink_already_accounted_for(self):
        """of "+ B" too much both are charged: the + stands on the printed =, whose bars are the ='s (scanjudge.superfluous)"""
        self.spaced_rows(True)

    def spaced_rows(self, superfluous):
        # ibm50 0112086_page09 (2027-01-01): a right reading of a double-spaced page's displays cost 193 findings, as one
        # map over all rows stretched the letters with the gaps. Each row is mapped as a line of its own (`row_parts`);
        # wrong rows, a wrong sign of other parts and a wrong letter of other holes still cost more than the right reading
        one = ["f(x) + g(y) &= a_1 x - b_2 y + c", "h(x) - k(y) &= \\frac{a + b}{c - d} + \\sum_{n=1}^{N} x_n", "u &= v + w"]
        two = ["\\alpha x + \\beta y = \\gamma", "x^2 - y^2 = (x - y)(x + y)"]
        show = lambda env, rows: "\\[\\begin{%s} %s \\end{%s}\\]" % (env, " \\\\ ".join(rows), env)
        with tempfile.TemporaryDirectory(prefix="test-judge-scan-rows-", dir=os.environ.get("TMPDIR")) as d:
            with open(os.path.join(d, "p.tex"), "w") as fh:
                fh.write("\\documentclass[11pt]{article}\\usepackage{amsmath}\\usepackage[a4paper,margin=28mm]{geometry}"
                         "\\pagestyle{empty}\\linespread{2}\\begin{document}\\noindent Let the two functions be given on "
                         "the interval and suppose that both are bounded there.\n%s\n\\noindent Then the sum of the two is "
                         "bounded as well and the limit exists for every point.\n%s\n\\noindent The same holds for the "
                         "product of both, which follows from the first statement above.\\end{document}\n"
                         % (show("aligned", one), show("gathered", two)))
            subprocess.run(["pdflatex", "-interaction=batchmode", "p.tex"], cwd=d, stdout=subprocess.DEVNULL, check=True)
            box = lambda y0, y1: {"top_left_x": 120, "top_left_y": y0, "width": 740, "height": y1 - y0}

            def cost(a, b):
                lines = [{"id": str(i), "type": t, "text": x, "region": box(*y)} for i, (t, x, y) in enumerate((
                    ("text", "Let the two functions be given on the interval and suppose that both are bounded there.",
                     (134, 160)), ("math", show("aligned", a), (189, 332)),
                    ("text", "Then the sum of the two is bounded as well and the limit exists for every point.",
                     (353, 378)), ("math", show("gathered", b), (408, 484)),
                    ("text", "The same holds for the product of both, which follows from the first statement above.",
                     (505, 531))))]
                with open(os.path.join(d, "r.lines.json"), "w") as fh:
                    json.dump({"pages": [{"page": 1, "page_width": 1000, "page_height": 1414, "lines": lines}]}, fh)
                out = io.StringIO()
                judge.judge(os.path.join(d, "p.pdf"), 1, os.path.join(d, "r.lines.json"), os.path.join(d, "w"), out=out,
                            route="scan")
                return self.residual(out.getvalue())
            right = cost(one, two)
            self.assertLess(right, 0.02, "a right reading at another row pitch")
            if superfluous:
                self.assertGreater(cost(one, ["\\alpha x + \\beta y + B = \\gamma", two[1]]) - right, 0.005)
                return
            for name, a, b, least in (
                    ("a row missing", [one[0], one[2]], two, 0.1), ("the last row missing", one[:2], two, 0.1),
                    ("rows in another order", one[::-1], two, 0.08), ("rows in another order", one, two[::-1], 0.05),
                    ("a row twice", [one[0], one[0], one[2]], two, 0.05), ("a row too many", one + one[2:], two, 0.008),   # + and w; u = v stand on the sum's n = 1
                    
                    ("two rows in one", [one[0] + one[1].replace("&", ""), one[2]], two, 0.1),
                    ("= for +", one[:2] + ["u &= v = w"], two, 0.01), ("B for x", one, [two[0], two[1].replace("x^2", "B^2")], 0.003)):
                with self.subTest(name):
                    self.assertGreater(cost(a, b) - right, least)

    def test_a_display_row_of_another_height_is_no_row_of_the_page(self):
        row = lambda y, h: [(x, y, x + 10, y + h, 0) for x in (0, 20, 40)]
        text, B = "\\begin{gathered} a \\\\ b \\end{gathered}", row(0, 20) + row(30, 20)
        far = row(100, 10) + row(160, 10)
        self.assertEqual(scanjudge.row_parts(text, far, list(range(6)), B, 0.5),
                         [([0, 1, 2], B[:3]), ([3, 4, 5], B[3:])])
        whole = [(list(range(6)), B)]
        self.assertEqual(scanjudge.row_parts(text, row(100, 10) + row(160, 40), list(range(6)), B, 0.5), whole)
        self.assertEqual(scanjudge.row_parts(text, row(100, 10) + row(105, 10), list(range(6)), B, 0.5), whole, "one band")
        self.assertEqual(scanjudge.row_parts("$a$", far, list(range(6)), B, 0.5), whole, "one row")

    def test_a_page_of_one_line_has_the_scale_its_width_and_height_agree_on(self):
        # ibm50f (2027-01-01): 9 pages of one or two displays took their scale from letter heights, which a scan's broken
        # letters halve: 0.24 to 0.71 for 1.0, and no character there fitted its ink
        set_ = [(x, 0, x + 20, 40, 0) for x in range(0, 400, 40)]
        broken = [(x, y, x + 20, y + 18, 0) for x in range(0, 400, 40) for y in (0, 21)]
        line = lambda A, B: (A, [(0, list(range(len(A))), B)])
        self.assertAlmostEqual(scanjudge.page_scale(*line(broken, set_)), 1.0, delta=0.05)
        long_ = set_ + [(x + 400, 0, x + 420, 40, 0) for x in range(0, 800, 40)]
        self.assertAlmostEqual(scanjudge.page_scale(*line(set_, long_)), 1.0, delta=0.05, msg="a reading three times too long")
        self.assertIsNone(scanjudge.page_scale([], []))

    def test_ink_a_little_off_every_letter_is_charged_where_the_set_one_is_far_off(self):
        # ibm50f (2027-01-01): a broken n stood 31 to 34 from every template and a B set on it 80 to 105, never charged
        cell = lambda ch, other, own, best: (ch, other, (0, 0, 1, 1), [0], own, best, False, False)
        right = [("x", "x", (0, 0, 1, 1), [0], 5, 5, False, False)] * 8
        found = lambda *w: len(cellshape.findings(right + [cell(*w)]))
        self.assertEqual(found("B", "n", 82, 31), 1)
        self.assertEqual(found("B", "n", 82, 36), 0, "the ink fits nothing")
        self.assertEqual(found("o", "n", 50, 33), 0, "an o is not far enough from a broken n")
        self.assertEqual(found("o", "n", 52, 29), 1)

    def test_a_line_that_breaks_a_word_off_the_page_s_is_not_charged_for_its_letters(self):
        # 0001113_page01 L23 and L24 (2027-01-01): a right line that ends a word early was mapped end to end, and most of
        # its letters were charged. What is off may cost the moved word, as missing and as drawn beside the line
        rows = ["paper is hardly accessible in many of the institutions while most of them have We",
                "would like to thank the two professors for their useful suggestions in placing it",
                "here and for the many discussions that we had with them on the first version of it",
                "which was read by several people who found the mistakes that are now corrected so",
                "that the reader may follow every step of the proof without the help of other books"]
        early = [rows[0][:-3], "We " + rows[1]] + rows[2:]
        with tempfile.TemporaryDirectory(prefix="test-judge-break-") as d:
            tex = "".join("\\hbox to 360pt{%s}\n" % r.replace(" ", "\\hfil\\ ") for r in rows)
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass{article}\\pagestyle{empty}\\parindent0pt\\begin{document}\\vbox{\\baselineskip14pt\n"
                         + tex + "}\\end{document}\n")
            subprocess.run(["pdflatex", "-interaction=batchmode", "page.tex"], cwd=d, stdout=subprocess.DEVNULL, check=True)
            pdf = os.path.join(d, "page.pdf")
            xml = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout
            first = [float(v) for v in WORD.findall(xml)[0]]
            x0, y0 = first[:2]
            wide, high = judge.page_size(pdf, 1)

            def score(name, texts):
                lines = [{"type": "text", "text": t, "region": {"top_left_x": x0 - 2, "top_left_y": y0 + 14 * k,
                          "width": 364, "height": 12}} for k, t in enumerate(texts)]
                os.makedirs(os.path.join(d, name), exist_ok=True)
                with open(os.path.join(d, name + ".json"), "w") as fh:
                    json.dump({"pages": [{"page": 1, "page_width": wide, "page_height": high, "lines": lines}]}, fh)
                out = io.StringIO()
                judge.judge(pdf, 1, os.path.join(d, name + ".json"), os.path.join(d, name), out=out, route="scan")
                s1 = re.search(r"^SCAN1 .*$", out.getvalue(), re.M)[0]
                return [int(re.search(r" %s (\d+)" % k, s1)[1]) for k in ("missing", "invented", "holes", "shape")]
            right, off = score("right", rows), score("early", early)
            self.assertLessEqual(sum(off) - sum(right), 2 * len("We"), (right, off))
            with mock.patch.object(scanjudge, "OUTER_WORDS", 0):
                self.assertGreater(sum(score("ends", early)) - sum(right), 20, "one map from end to end")

    def test_rows_beside_a_brace_or_touching_are_parted(self):
        # 0012090_page10 (2027-01-01): a brace over three rows left no white band, and a fraction's foot stood lower than
        # the next row's tilde: one map over all rows, and no sign planted there was seen
        row = lambda y, h, at=(20, 40, 60): [(x, y, x + 10, y + h, 0) for x in at]
        text = "\\begin{aligned} a \\\\ b \\\\ c \\end{aligned}"
        B = row(0, 40) + row(60, 40) + row(120, 40)
        want = [[0, 1, 2], [3, 4, 5], [6, 7, 8]]
        parts = lambda A: [js for js, _ in scanjudge.row_parts(text, A, list(range(len(A))), B, 0.5)]
        plain = row(100, 20) + row(130, 20) + row(160, 20)
        self.assertEqual(parts(plain), want)
        brace = plain + [(0, 98, 9, 182, 0)]
        got = parts(brace)
        self.assertEqual([js[:3] for js in got], want)
        self.assertEqual(sorted(j for js in got for j in js), list(range(10)), "the brace stays in one row: missing ink")
        touching = row(100, 20) + row(130, 20) + row(147, 20)
        self.assertEqual(parts(touching), want)
        self.assertEqual(len(parts(row(100, 20) + row(103, 20) + row(106, 20))), 1, "one row of ink is not three")

    def test_scan_route(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-scan-") as d:
            res, good = self.run_scan(d, "good", self.LINE)
            _, worse = self.run_scan(d, "drop", "Wenn also die gegeben sind, so findet man die Wurzeln.")
            _, broken = self.run_scan(d, "broken", "Wenn also \\input{no-such-file-anywhere}")   # fatal at once
            for t in (good, worse, broken):
                self.assertIn(scanjudge.BLIND, t)                               # G3
            self.assertIn("STATUS OK", good)
            self.assertGreater(res["comps"], 50)
            self.assertLess(self.residual(good), self.residual(worse))
            # a line that fails as LaTeX is set as written, in typewriter (scanjudge.verbatim_tex), and judged
            self.assertIn("V L0 VERBATIM", broken)
            self.assertNotIn("N L0 NOT_SET", broken)
            real = judge.compile_group                         # G2's other door: no snippet PDF at all (the
            judge.compile_group = lambda jobs, pre, wd, *a: (os.path.join(wd, "none.pdf"), [({}, set(), 0)])
            try:                                               # experiment's three documents that broke whole)
                out = io.StringIO()
                judge.judge(os.path.join(d, "good", "page.pdf"), 1, os.path.join(d, "good", "r.lines.json"),
                            os.path.join(d, "good", "g2"), out=out, route="scan")
            finally:
                judge.compile_group = real
            self.assertIn("N L0 NOT_SET no snippet PDF: ", out.getvalue())               # and what pdflatex said
            with open(os.path.join(d, "good", "g2", "lines.log"), "w") as fh:
                fh.write("This is pdfTeX\n! I can't write on file `lines.pdf'.\n")
            self.assertEqual(scanjudge.latex_error(os.path.join(d, "good", "g2")), "! I can't write on file `lines.pdf'.")
            self.assertEqual(scanjudge.latex_error(os.path.join(d, "nowhere")), "no lines.log")
            summary = re.search(r"^SCAN1 .*$", broken, re.M)[0]               # "Wenn also" found on the page
            self.assertLess(int(re.search(r" missing (\d+)", summary)[1]), int(re.search(r" comps (\d+)", summary)[1]))


class ScanVerbatimListing(unittest.TestCase):
    """held-out lib:bd92b1f3ff42 p196: LaTeX source listings beside their tables, read verbatim by both readers. Set
    as LaTeX, 29 lines failed (\\newcolumntype undefined, a misplaced \\omit), each costing its whole ink"""
    LINE = "\\texttt{\\char92 newcolumntype\\char123 N\\char125\\char123 >\\char123\\char92 footnotesize\\char125 l\\char125}"

    run_scan, residual = JudgeScanRoute.run_scan, JudgeScanRoute.residual

    def test_a_listing_line_is_set_as_written(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-scan-verbatim-") as d:
            _, out = self.run_scan(d, "listing", "\\newcolumntype{N}{>{\\footnotesize}l}")
            _, wrong = self.run_scan(d, "wrong", "\\newcolumntype{Q}{>{\\small}r}")
        self.assertIn("V L0 VERBATIM", out)
        self.assertNotIn("NOT_SET", out)
        summary = re.search(r"^SCAN1 .*$", out, re.M)[0]
        self.assertLess(int(re.search(r" missing (\d+)", summary)[1]), 0.2 * int(re.search(r" comps (\d+)", summary)[1]))
        self.assertLess(self.residual(out), self.residual(wrong), "and judged: a wrong listing costs more")

    def test_a_definition_left_open_costs_its_line_not_the_page(self):
        # open page lib:98f45db50a83 p396: a text line of TeX source, \\def\\endbox{..., read every later line into
        # the definition, pdflatex stopped at the file's end with no PDF and named no line: the page was NO_INK
        self.assertEqual(judge.open_braces("\\def\\endbox{\\egroup"), 1)
        self.assertEqual(judge.open_braces("a \\{ b \\\\ {c} \\char123{}"), 0)
        keep = self.LINE
        self.LINE = "\\texttt{\\char92 def\\char92 endbox\\char123\\char92 egroup}"
        try:
            with tempfile.TemporaryDirectory(prefix="test-judge-scan-runaway-") as d:
                _, out = self.run_scan(d, "open", "\\def\\endbox{\\egroup")
        finally:
            self.LINE = keep
        self.assertIn("V L0 VERBATIM", out)
        self.assertIn("STATUS OK", out)
        self.assertNotIn("NOT_SET", out)

    def test_the_specials_are_set_by_code(self):
        self.assertEqual(scanjudge.verbatim_tex("a\\b{c}% --"),
                         "{\\ttfamily\\fontencoding{T1}\\selectfont a\\char92{}b\\char123{}c\\char125{}\\char37{}\\ "
                         "\\char45{}\\char45{}}")


class ScanCodeLine(unittest.TestCase):
    """a line typed code is verbatim text (coordinator 2026-12-24): pdfreader's correct reading of a typewriter line
    "\\cmidrule(r){1-1}\\cmidrule(lr){2-2}", printed on the page, was set as LaTeX and drew table rules (+0.041)"""
    READ = "\\cmidrule(r){1-1}\\cmidrule(lr){2-2} % rules"
    # the fixture's listing compiles as LaTeX into other ink than its printed characters (\\cmidrule, without
    # booktabs, fails and is set verbatim either way)
    RULE = "\\LaTeX{} % logo"
    LINE = "\\texttt{\\char92 LaTeX\\char123\\char125\\ \\char37\\ logo}"

    run_scan, residual = JudgeScanRoute.run_scan, JudgeScanRoute.residual

    def test_which_lines_are_their_characters(self):
        self.assertFalse(judge.code_markup(self.READ))
        self.assertFalse(judge.code_markup("hint 209 QUIZ xml:id"))           # no command: its characters
        for t in ("\\texttt{idt} 130 RT \\texttt{style,}", "\\textbf{m:math} 114 – $\\langle$CMel$\\rangle$+",
                  "\\textbf{int} \\textbackslash{}n"):                       # pdfdrill's face markup
            self.assertTrue(judge.code_markup(t), t)
        self.assertFalse(judge.code_markup("xticklabels = {-1, $-\\frac{1}{2}$, 1},"))   # maths only: a listing
        self.assertEqual(judge.code_tex("a = {$x$}"), "a = \\char123{}\\char36{}x\\char36{}\\char125{}")
        self.assertEqual(judge.code_tex("\\cmidrule(r){1-1} 5%"),
                         "\\char92{}cmidrule(r)\\char123{}1-1\\char125{} 5\\char37{}")
        self.assertEqual(scanjudge.line_text({"type": "code", "text": self.READ}), scanjudge.verbatim_tex(self.READ))
        mark = "\\texttt{idt} 130 | RT"
        self.assertEqual(scanjudge.line_text({"type": "code", "text": mark}),
                         scanjudge.bars(scanjudge.unface(judge.code_tex(mark))))
        for typ in ("text", "math"):                                          # every other line as before
            ln = {"type": typ, "text": self.READ}
            self.assertEqual(scanjudge.line_text(ln), scanjudge.bars(scanjudge.unface(judge.line_tex(ln))))

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_a_printed_listing_typed_code_is_judged_on_its_characters(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-scan-code-") as d:
            _, code = self.run_scan(d, "code", self.RULE, typ="code")
            _, text = self.run_scan(d, "text", self.RULE)
        self.assertNotIn("VERBATIM", code)                                    # set as written at once
        self.assertNotIn("NOT_SET", code)
        summary = re.search(r"^SCAN1 .*$", code, re.M)[0]
        self.assertLess(int(re.search(r" missing (\d+)", summary)[1]), 0.2 * int(re.search(r" comps (\d+)", summary)[1]))
        self.assertNotIn("VERBATIM", text)                                    # typed text: LaTeX, a rule
        self.assertLess(self.residual(code), self.residual(text), "the same characters typed text are set as LaTeX")


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class ScanLeaders(unittest.TestCase):
    """dot leaders of a contents row, which no reader writes, are counted on their own (`leaders`), and missing and the
    residual keep them (coordinator 2026-12-24); a row of decimals' points is not leaders (open scan contents pages
    lib:96385cf82e22 p11, lib:df63d1c02d06 p15, lib:240f90bd7bcc p4: 799 of 854, 2602 of 2891, 1531 of 1608)"""
    LINE = "Notes\\dotfill 388\\\\ 0.5\\quad 1.5\\quad 2.5\\quad 3.5\\quad 4.5\\quad 5.5"

    run_scan, residual = JudgeScanRoute.run_scan, JudgeScanRoute.residual

    def test_leaders_are_counted_beside_missing(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-scan-leaders-") as d:
            _, out = self.run_scan(d, "toc", "Notes 388 05 15 25 35 45 55")
            A = scanjudge.components(scanjudge.render(os.path.join(d, "toc", "page.pdf"), os.path.join(d, "pg"), 1)[0])
        s1 = re.search(r"^SCAN1 .*$", out, re.M)[0]
        missing, lead = int(re.search(r" missing (\d+)", s1)[1]), int(re.search(r" leaders (\d+)", s1)[1])
        self.assertGreaterEqual(lead, 20)                                     # the dots the reading does not write
        # all of them leaders and still missing; beside them only dots the reading drops as well: the six decimal
        # points of "05 15 .." (a word map laid "05" over "0.5" and covered its point) and the row's end dots
        self.assertLessEqual(lead, missing)
        self.assertLessEqual(missing - lead, 8)
        # the residual keeps them, up to the line's cap (its absence: the row's ink is nearly all leaders)
        self.assertGreaterEqual(self.residual(out), missing / int(re.search(r" comps (\d+)", s1)[1]) - 1e-9)
        self.assertLessEqual(self.residual(out), 1.0)
        # both classes on the page: the leaders on the first row's baseline, the decimal points on the second's
        hs = sorted(c[3] - c[1] for c in A)
        taken = scanjudge.leaders(A, hs[int(scanjudge.LEADER_HEIGHT * len(hs))])
        rows = sorted({c[3] for c in A if c[3] - c[1] <= 8})                 # dot-sized ink: two baselines
        base = {A[j][3] for j in taken}
        self.assertGreaterEqual(len(taken), 20)
        self.assertEqual(len(base), 1, base)
        points = [c for c in A if c[3] - c[1] <= 8 and c[3] > max(base) + 10]
        self.assertEqual(len(points), 6, rows)                                # the six decimal points exist
        self.assertFalse(any(A.index(c) in taken for c in points))


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class MathbColonEquals(unittest.TestCase):
    """mathb's := and =: are one glyph each (TeX-mathb10 "15, "16; U+2013, U+2014 in the PDF), which amsmath has no
    command for: a reading's ":=" and "=:" pair with it as one unit, as mathabx's own \\coloneq does (coordinator
    2026-12-25; open lib:36d21996423d p9, ours' correct := 7 -> 9 findings before)"""
    PAGE = "$L\\coloneq x$, $y\\eqcolon M$"

    def findings(self, d, name, read):
        _, out = _accent_case(d, name, self.PAGE, read, preamble="\\usepackage{mathabx}", route="glyph")
        return [l for l in out if l.startswith(("U ", "F ")) or l.startswith("G ") and l.split()[-1] == "g"]

    def test_two_characters_pair_with_the_one_glyph(self):
        self.assertEqual(judge.mathb_pairs([("&#x2013;", 10, 0, 14, 5, 14, 0, "AB+TeX-mathb10", 1),
                                            ("&#x2013;", 20, 0, 24, 5, 24, 0, "CMR10", 1)]),
                         [(":", 10, 0, 14, 5, 14, 0, "AB+TeX-mathb10", 1),
                          (judge.MATHB_EQUAL, 12.0, 0, 12.0, 5, 12.0, 0, "AB+TeX-mathb10", 1),
                          ("&#x2013;", 20, 0, 24, 5, 24, 0, "CMR10", 1)])     # an en dash elsewhere stays one
        with tempfile.TemporaryDirectory(prefix="test-judge-mathb-") as d:
            pair = self.findings(d, "pair", "$L:=x$, $y=:M$")
            named = self.findings(d, "named", "$L\\coloneq x$, $y\\eqcolon M$")
            wrong = self.findings(d, "wrong", "$L-x$, $y-M$")
        self.assertEqual(pair, [])
        self.assertEqual(named, [])
        self.assertGreaterEqual(len(wrong), 4)                                # both units, and the reading's -


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class BornCodeLine(unittest.TestCase):
    """a printed listing typed code, on a born CM page: set as its characters, in cmtt itself (OT1), so its hyphens
    are CMTT's and not cm-super's SFTT (made-up page tt-source, pdfreader-fb: 7 hyphens flagged)"""

    def test_listing_characters_in_cmtt(self):
        page = ("\\texttt{\\char92 cmidrule(lr)\\char123 2-2\\char125\\char92 cmidrule(lr)\\char123 3-4\\char125"
                "\\ \\char37\\ a-b}")
        for size in ("10pt", "11pt"):                                        # cmtt, and cmtt10 scaled to 10.95 pt
            with tempfile.TemporaryDirectory(prefix="test-judge-code-") as d:
                _, out = _accent_case(d, "p", page, "\\cmidrule(lr){2-2}\\cmidrule(lr){3-4} % a-b", route="glyph",
                                      typ="code", size=size)
            text = "\n".join(out)
            self.assertNotIn("NOT_COMPILED", text, size)
            j = re.search(r"^JUDGE1 .*$", text, re.M)[0]
            self.assertEqual(re.search(r" a_unpaired (\d+)", j)[1], "0", size)
            self.assertEqual(re.search(r" flagged (\d+)", j)[1], "0", size)
            self.assertNotIn("SFTT", text, size)

    def test_a_roman_code_line_stays_roman(self):
        self.assertTrue(judge.tt_line(["AB+CMTT10", "CD+SFTT1000", "EF+CMR10"]))
        self.assertFalse(judge.tt_line(["AB+CMR10", "CD+CMR10", "EF+CMTT10"]))
        self.assertFalse(judge.tt_line([]))
        with tempfile.TemporaryDirectory(prefix="test-judge-code-") as d:     # pdfdrill's code-typed table row, roman
            _, out = _accent_case(d, "p", "hint 209 QUIZ xml:id, style", "hint 209 QUIZ xml:id, style", route="glyph",
                                  typ="code")
        j = re.search(r"^JUDGE1 .*$", "\n".join(out), re.M)[0]
        self.assertEqual(re.search(r" flagged (\d+)", j)[1], "0")
        self.assertEqual(re.search(r" a_unpaired (\d+)", j)[1], "0")


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class ScanBars(unittest.TestCase):
    """bars a reader types (alex1 p21, glyphdrill3-66): text '|' set as a stroke without CM's side white, so "||X||"
    is not cut into one-bar words; U+2223 set from the maths font, never a line dropped as unsettable"""

    def test_text_bars_and_maths_bars(self):
        B = scanjudge.BAR
        self.assertEqual(scanjudge.bars("||X||"), B + B + "X" + B + B)
        self.assertEqual(scanjudge.bars("a|b"), "a" + B + "b")
        for t in ("\\(\\|X\\|\\)", "$|x|$", "$$|x|$$", "\\[|x|\\]", "$\\left| x \\right|$"):
            self.assertEqual(scanjudge.bars(t), t)          # maths keeps the maths font's glyph (Gemma4's \\|X\\|)
        self.assertEqual(scanjudge.bars("$|x|$ and |y|"), "$|x|$ and " + B + "y" + B)
        self.assertEqual(scanjudge.bars("x| y"), "x" + B + " y")
        self.assertIn(" y", judge.latex_text(scanjudge.bars("x| y")))  # the space after a bar stays (braced kern)

    def residual(self, lines):
        return float(re.search(r" residual (\S+)$", next(ln for ln in lines if ln.startswith("SCAN1")))[1])

    def test_a_typed_bar_scores_no_worse_than_an_l(self):
        """the printed double bar read as '||' (right) and as 'll' (wrong, the blind class's l/|): the right one
        scored worse while its bars came apart into words of their own"""
        page = "Then the matrix $\\|X\\|$ corresponding to this new mode is left invariant."
        with tempfile.TemporaryDirectory(prefix="test-scan-bars-") as d:
            _, bar = _accent_case(d, "bar", page, "Then the matrix ||X|| corresponding to this new mode is left "
                                                  "invariant.", route="scan")
            _, ell = _accent_case(d, "ell", page, "Then the matrix llXll corresponding to this new mode is left "
                                                  "invariant.", route="scan")
            self.assertFalse([ln for ln in bar if "invented-word" in ln], bar)
            self.assertLessEqual(self.residual(bar), self.residual(ell))

    def test_u2223_is_set_not_dropped(self):
        self.assertIn("\\mid", judge.latex_text("a ∣ b"))
        with tempfile.TemporaryDirectory(prefix="test-scan-mid-") as d:
            _, out = _accent_case(d, "mid", "The set $\\{x \\mid x > 0\\}$ is open.", "The set {x ∣ x > 0} is "
                                                                                       "open.", route="scan")
            self.assertFalse([ln for ln in out if "UNSETTABLE" in ln], out)
            self.assertIn(" lines_judged 1 ", next(ln for ln in out if ln.startswith("SCAN1")))


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class ScanSwap(unittest.TestCase):
    """t/n substitutions, the one same-topology pair the scan residual now sees (`scanjudge.swaps`): a reading that
    swaps them pays, the right reading does not, a maths letter is not tested, and the face guard and the margin each
    hold the finding back (both sides of each)"""
    PAGE = "Die neue Wirkung entsteht dann, wenn man nicht mit dem Gesetz rechnet."
    SWAP = "Die neue Wirkung entsteht dann, wenn man nicht mit dem Gesenz rechnet."      # the t of "Gesetz" read n

    def swaps(self, d, name, page, read):
        _, out = _accent_case(d, name, page, read, route="scan")
        return [ln for ln in out if " swap " in ln], next(ln for ln in out if ln.startswith("SCAN1"))

    def test_a_scan_judge_leaves_no_image(self):
        # a page and a snippet page per line stayed in every scan judge's folder (board156: scan-page-N, dozens of
        # scan-snip-N per column; coordinator, 2026-12-02), and the swap templates beside them
        keep = dict(scanjudge._SWAP_T)
        scanjudge._SWAP_T.clear()
        try:
            with tempfile.TemporaryDirectory(prefix="test-scan-img-") as d:
                _, out = _accent_case(d, "img", self.PAGE, self.SWAP, route="scan")
                self.assertTrue(any(ln.startswith("SCAN1") for ln in out), "the scan route ran")
                self.assertTrue(any(" swap " in ln for ln in out), "it read its images: the swap was found")
                left = [os.path.join(r, f) for r, _, fs in os.walk(os.path.join(d, "img", "w")) for f in fs
                        if re.search(r"\.(?:pgm|ppm|pbm|pnm|png)$", f)]
                self.assertEqual(left, [])
        finally:
            scanjudge._SWAP_T.clear()
            scanjudge._SWAP_T.update(keep)

    def test_the_templates_leave_no_files(self):
        # two full-page PGMs, ~35 MB each, were left per scan judge (board_run: 2.1 GB in a six-page gate)
        keep = dict(scanjudge._SWAP_T)
        scanjudge._SWAP_T.clear()
        try:
            with tempfile.TemporaryDirectory(prefix="test-swap-t-") as d:
                T = scanjudge._swap_templates(d)
                self.assertEqual(sorted(T), ["n", "t"])
                self.assertNotEqual(T["t"][0], T["n"][0])
                self.assertEqual(os.listdir(d), [])
        finally:
            scanjudge._SWAP_T.clear()
            scanjudge._SWAP_T.update(keep)

    def test_a_swap_pays_and_the_right_reading_does_not(self):
        with tempfile.TemporaryDirectory(prefix="test-scan-swap-") as d:
            bad, s1 = self.swaps(d, "bad", self.PAGE, self.SWAP)
            good, s2 = self.swaps(d, "good", self.PAGE, self.PAGE)
            self.assertEqual([ln.split()[3:5] for ln in bad], [["n", "t"]], bad)
            self.assertEqual(good, [])
            self.assertIn(" swaps 1 ", s1)
            self.assertIn(" swaps 0 ", s2)
            r = lambda s: float(re.search(r" residual (\S+)$", s)[1])
            self.assertGreater(r(s1), r(s2))

    def test_a_maths_letter_is_not_tested(self):
        with tempfile.TemporaryDirectory(prefix="test-scan-swap-m-") as d:
            got, _ = self.swaps(d, "m", "Es gilt $n + t = 2$ und damit $t = n$ hier.", "Es gilt $t + t = 2$ und damit "
                                                                                       "$t = t$ hier.")
            self.assertEqual(got, [])

    def test_the_guard_and_the_margin_hold_it_back(self):
        for name, value in (("SWAP_FIT_MAX", 0.0), ("SWAP_MARGIN", 1e9)):
            real = getattr(scanjudge, name)
            setattr(scanjudge, name, value)
            try:
                with tempfile.TemporaryDirectory(prefix="test-scan-swap-g-") as d:
                    got, s = self.swaps(d, "bad", self.PAGE, self.SWAP)
                self.assertEqual(got, [], name)
                self.assertIn(" swaps 0 ", s)
            finally:
                setattr(scanjudge, name, real)


class ScanPictures(unittest.TestCase):
    """a picture's stipple is not text (heldout2 lib:df3bd169de3c p1: 600 of 713 missing components were the dots of
    two drawings). Sizes from that page at 300 dpi: letters 21 px high (upper-half median 26), stipple 4 px, a
    drawing's large component several hundred px; a scanned drawing's dark pixels mostly mid grey, and so are a
    grey heading's"""

    class Img:
        def __init__(self, w, h):
            self.width, self.height, self.dpi = w, h, (300, 300)
            self.px = bytearray(b"\xff" * (w * h))

        def paint(self, box, grey):
            for y in range(box[1], box[3]):
                self.px[y * self.width + box[0]: y * self.width + box[2]] = bytes([grey]) * (box[2] - box[0])

        @property
        def gray(self):
            return bytes(self.px)

    def page(self, figure, speck_grey=128, letters=False):
        img, A = self.Img(900, 600), []
        if figure:                                         # a drawing's large component, top left: its strokes
            A.append((0, 0, 300, 300, 0)); img.paint((0, 0, 300, 100), 128); img.paint((290, 0, 300, 300), 128)
        for y in range(210, 290, 12):                      # stipple (or letters) inside its box, and in a far block
            for x0 in (10, 610):
                for x in range(x0, x0 + 80, 12):
                    box = (x, y, x + 4, y + (21 if letters else 4))
                    A.append(box + (0,)); img.paint(box, speck_grey)
        return img, A

    def found(self, img, A):
        tl = [j for j, c in enumerate(A) if c[3] - c[1] <= 2.5 * 26 and c[2] - c[0] <= 5 * 26]   # judge_scan's
        return {A[j][0] // 300 for j in scanjudge.pictures(img, A, tl, 26)}

    def test_stipple_beside_a_drawing_is_picture_ink(self):
        self.assertEqual(self.found(*self.page(figure=True)), {0}, "the block by the drawing, not the far one")

    def test_stipple_running_past_the_drawing_is_reached_by_growth(self):
        img, A = self.page(figure=True)
        for y in range(210, 290, 12):                      # on through the drawing's box into the next block
            for x in range(94, 390, 12):
                A.append((x, y, x + 4, y + 4, 0)); img.paint((x, y, x + 4, y + 4), 128)
        tl = [j for j, c in enumerate(A) if c[3] - c[1] < 100]
        got = {A[j][0] // 100 for j in scanjudge.pictures(img, A, tl, 26)}
        self.assertEqual(got, {0, 1, 2, 3}, "block 3 lies outside the box; block 6 is the far one")

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_judge_scan_leaves_picture_ink_out_of_the_count(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-scanpic-") as d:
            route = JudgeScanRoute()
            res, _ = route.run_scan(d, "plain", JudgeScanRoute.LINE)
            self.assertEqual(res["picture"], 0)
            self.assertGreater(res["comps"], 50)
            real = scanjudge.pictures
            scanjudge.pictures = lambda img, A, tl, big: set(tl)          # every small component in a picture
            try:
                res, out = route.run_scan(d, "all", JudgeScanRoute.LINE)
            finally:
                scanjudge.pictures = real
            self.assertEqual((res["comps"], res["picture"] > 50), (0, True))
            self.assertIn("STATUS NO_INK", out)

    def mixed(self, letter_grey):
        img, A = self.page(figure=True)                    # stipple inside the drawing's box, as above
        for x in (20, 44, 68):                             # and three letters among it
            box = (x, 240, x + 6, 261)                     # 6 px: the block stays mostly mid grey
            A.append(box + (0,)); img.paint(box, letter_grey)
        for x in range(610, 800, 16):                      # the page's own letters, black, in a text column
            box = (x, 500, x + 10, 521)
            A.append(box + (0,)); img.paint(box, 0)
        tl = [j for j, c in enumerate(A) if c[3] - c[1] < 100]
        pic = scanjudge.pictures(img, A, tl, 26)
        return {A[j][1] for j in pic if A[j][3] - A[j][1] > 13}, len([j for j in pic if A[j][3] - A[j][1] <= 13])

    def test_a_black_letter_in_a_picture_block_stays_text(self):
        # lib:554f13574fa5 p2: a caption line under a photo, its letters among the photo's edge specks
        letters, specks = self.mixed(0)
        self.assertEqual((letters, specks), (set(), 49))

    def test_a_grey_letter_high_blob_in_a_picture_block_is_picture(self):
        letters, specks = self.mixed(128)                  # a drawing's stroke: mid grey, as the stipple
        self.assertEqual((letters, specks), ({240}, 49))

    def test_without_a_drawing_grey_dots_stay_text(self):
        self.assertEqual(self.found(*self.page(figure=False)), set())

    def test_grey_letters_beside_a_drawing_stay_text(self):
        img, A = self.page(figure=True, letters=True)
        for y in range(380, 580, 40):                      # the page's own letters, black and the most of them:
            for x in range(610, 800, 16):                  # grey ones have no black core, so only their size
                box = (x, y, x + 10, y + 21)               # keeps them text here
                A.append(box + (0,)); img.paint(box, 0)
        self.assertEqual(self.found(img, A), set())

    def test_a_black_screen_beside_a_drawing_is_picture(self):
        # lib:7a9534484e30 p9: printed halftone faces, black dots, 12-26 of them to a block (q10-q50)
        self.assertEqual(self.found(*self.page(figure=True, speck_grey=0)), {0})

    def test_a_few_black_dots_beside_a_drawing_stay_text(self):
        img, A = self.page(figure=True, speck_grey=0)
        keep = [c for c in A if not (c[1] >= 210 and c[0] < 100 and (c[0] - 10) // 12 >= 1)]   # 1 of 7 per row
        self.assertLess(sum(c[1] >= 210 and c[0] < 100 for c in keep), scanjudge.PIC_SCREEN)
        self.assertEqual(self.found(img, keep), set())

    def test_a_rule_seeds_no_picture(self):
        # cam-cocuma87 p8: a table's rules (0.1-0.2 of the letter height thick) took its header letters
        img, A = self.page(figure=False)
        A.append((0, 200, 300, 203, 0)); img.paint((0, 200, 300, 203), 128)
        self.assertEqual(self.found(img, A), set())
        img, A = self.page(figure=True)                    # and a drawing does, the rule beside it or not
        A.append((0, 200, 300, 203, 0)); img.paint((0, 200, 300, 203), 128)
        self.assertEqual(self.found(img, A), {0})


class ScanFloorUnit(unittest.TestCase):
    """the scan route's setting (board 114: a reading equal to the reference scored 0.31-0.40 from the setting alone)"""

    def test_unface_keeps_the_content(self):
        self.assertEqual(scanjudge.unface("\\textsc{Figure} 30. \\textit{Finding the path}"), "Figure 30. Finding the path")
        self.assertEqual(scanjudge.unface("\\textbf{a \\textit{b} c} d \\(x_{1}\\)"), "a b c d \\(x_{1}\\)")
        self.assertEqual(scanjudge.unface("\\textit{a \\{ b} c"), "a \\{ b c")          # an escaped brace stays
        self.assertEqual(scanjudge.unface("\\mathrm{S} and \\textup{x}"), "\\mathrm{S} and \\textup{x}")

    def test_words_split_at_a_gap(self):
        # US6100897A p18 at 300 dpi: x-height letters 22 px tall, 2-4 px apart inside a word, 12-16 px between words
        word = lambda x0, n: [(x0 + 16 * k, 100, x0 + 16 * k + 13, 122) for k in range(n)]
        cs = word(0, 3) + word(61, 2) + word(106, 4)
        self.assertEqual([len(w) for w in scanjudge.words(cs[::-1])], [3, 2, 4])
        self.assertEqual(scanjudge.words([]), [])

    @staticmethod
    def _reference_warp(fr, fp, band, step, k=None):
        """the warp as first written (560b7f8): dict cells, the cost a function. warp_columns must equal it exactly"""
        n, m = len(fr), len(fp)
        k = m / n if k is None else k
        D, back = [dict() for _ in range(n)], [dict() for _ in range(n)]

        def cost(a, b):
            e = abs(a[0] - b[0])
            if (a[1] < 0) != (b[1] < 0):
                return e + 0.5
            return e + (abs(a[1] - b[1]) + abs(a[2] - b[2]) if a[1] >= 0 else 0.0)
        for i in range(n):
            d0 = int(i * k)
            for j in range(max(0, d0 - band), min(m, d0 + band + 1)):
                if i == 0 and j == 0:
                    D[0][0], back[0][0] = cost(fr[0], fp[0]), None
                    continue
                best, how = math.inf, None
                if i and j - 1 in D[i - 1]:
                    best, how = D[i - 1][j - 1], (i - 1, j - 1)
                if i and j in D[i - 1] and D[i - 1][j] + step < best:
                    best, how = D[i - 1][j] + step, (i - 1, j)
                if j - 1 in D[i] and D[i][j - 1] + step < best:
                    best, how = D[i][j - 1] + step, (i, j - 1)
                if how is not None:
                    D[i][j], back[i][j] = best + cost(fr[i], fp[j]), how
        hit = collections.defaultdict(list)
        i = max((i for i in range(n) if D[i]), default=-1)
        if i < 0:
            return [x * k for x in range(n)]
        j = min(D[i], key=lambda j: D[i][j] + step * abs(j - min(m - 1, int(i * k))))
        while True:
            hit[i].append(j)
            if back[i][j] is None:
                break
            i, j = back[i][j]
        return [sum(hit[x]) / len(hit[x]) if x in hit else x * k for x in range(n)]

    def test_the_warp_equals_its_reference(self):
        # profiles from a small alphabet, so equal neighbouring columns (the cost reuse) and empty ones (the empty
        # row) occur, and every band, step and diagonal slope the loop treats apart
        rnd = random.Random(7)

        def col():
            if rnd.random() < 0.3:
                return (0.0, -1.0, -1.0)
            t = rnd.choice([0.0, 0.2, 0.4])
            return (rnd.choice([0.1, 0.25, 0.5]), t, t + rnd.choice([0.2, 0.5]))
        reused = 0
        for _ in range(1500):
            fr = [col() for _ in range(rnd.randint(1, 40))]
            fr = [c for c in fr for _ in range(rnd.choice([1, 1, 2, 3]))]
            fp = [col() for _ in range(rnd.randint(1, 60))]
            reused += sum(a == b and a[1] >= 0 for a, b in zip(fr, fr[1:]))
            args = (fr, fp, rnd.randint(0, 8), rnd.choice([0.0, 0.2, 0.5]), rnd.choice([None, 1.0, 0.5, 2.0]))
            want = self._reference_warp(*args)
            self.assertEqual(scanjudge._warp_columns_py(*args), want, args)
            self.assertEqual(scanjudge.warp_columns(*args), want, args)     # build/libwarp.so where it is built
        self.assertGreater(reused, 1000)                  # the reuse branch was reached

    def test_the_c_warp_equals_the_python_one_with_windows(self):
        # the fine pass's form: a window per rendered column (some empty: rows past the page line), and the path's
        # cells. Byte-identical, so the C warp changes no output
        rnd = random.Random(11)
        for _ in range(800):
            n, m = rnd.randint(1, 50), rnd.randint(1, 50)
            col = lambda: (0.0, -1.0, -1.0) if rnd.random() < 0.3 else (rnd.random(), rnd.random() / 2, 0.5 + rnd.random() / 2)
            fr, fp = [col() for _ in range(n)], [col() for _ in range(m)]
            win = []
            for i in range(n):
                c = int(i * m / n) + rnd.randint(-3, 3)
                win.append((0, 0) if rnd.random() < 0.05 else (max(0, min(m - 1, c - rnd.randint(0, 6))), min(m, max(1, c + rnd.randint(1, 6)))))
            a, b = [], []
            got = scanjudge.warp_columns(fr, fp, 0, 0.2, 1.0, win, a)
            self.assertEqual(got, scanjudge._warp_columns_py(fr, fp, 0, 0.2, 1.0, win, b))
            self.assertEqual(a, b)

    @unittest.skipUnless(os.path.exists(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                                     "build", "libwarp.so")), "build/libwarp.so not built (make)")
    def test_a_built_c_warp_is_used(self):
        self.assertIsNotNone(scanjudge._warp_lib())       # a library that fails to load would fall back unseen
        scanjudge.line_map(b"\xff" * 4, 2, b"\xff" * 4, 2, 2, [0, 1], 2)
        self.assertIsNotNone(scanjudge._CLIBS["libwarp.so", "line_map"])  # and line_map, loaded by name

    @staticmethod
    def _nest_components(m):
        from inkdrill import nest
        return [(r.x0, r.y0, r.x1, r.y1, r.area, holes) for r, holes in nest.ink_only(m).pairs()]

    def test_ink_components_equal_nest(self):
        # every density from specks to near-solid, so runs touch diagonally, merge late (a U joined at its foot,
        # whose root is not its first run's) and close cycles; nest.ink_only is the oracle, ids and holes included
        from inkdrill.raster import InkMask
        rnd = random.Random(5)
        for _ in range(400):
            w, h = rnd.randint(1, 40), rnd.randint(1, 30)
            d = rnd.choice([0.05, 0.3, 0.5, 0.7, 0.95])
            m = InkMask(bytes(255 if rnd.random() < d else 0 for _ in range(w * h)), w, h)
            self.assertEqual(scanjudge.ink_components(m), self._nest_components(m))

    def test_a_ring_has_one_hole_and_a_u_none(self):
        from inkdrill.raster import InkMask
        rows = ["........",
                ".###..#.",
                ".#.#..#.",
                ".###..#.",
                "......#.",
                "#.#.###.",
                "###....."]
        m = InkMask(bytes(255 if c == "#" else 0 for r in rows for c in r), 8, 7)
        got = scanjudge.ink_components(m)
        self.assertEqual(got, self._nest_components(m))
        self.assertEqual([(g[0], g[1], g[5]) for g in got], [(1, 1, 1), (4, 1, 0), (0, 5, 0)])   # ring, L, U

    @unittest.skipUnless(os.path.exists(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                                     "build", "liblabel.so")), "build/liblabel.so not built (make)")
    def test_a_built_c_labeller_is_used(self):
        from inkdrill.raster import InkMask
        scanjudge.ink_components(InkMask(b"\xff", 1, 1))
        self.assertIsNotNone(scanjudge._CLIBS["liblabel.so", "label_components"])   # a library that fails to load
        #                                                                              would fall back unseen

    @unittest.skipUnless(os.path.exists(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                                     "build", "libshape.so")), "build/libshape.so not built (make)")
    def test_a_built_c_normalise_is_used_and_equals_classify(self):
        # the page mask's box through c/shape/shape.c equals classify.normalise of its crop; a library that fails
        # to load would fall back unseen (tests-c/test_shape.py holds the edge cases)
        from inkdrill import classify
        from inkdrill.raster import InkMask
        rnd = random.Random(3)
        w, h = 37, 23
        m = InkMask(bytes(rnd.choice((0, 255)) if rnd.random() < 0.2 else 0 for _ in range(w * h)), w, h)
        for x0, y0, x1, y1 in ((0, 0, w, h), (3, 4, 20, 9), (30, 0, 37, 23), (5, 5, 5, 9), (2, 2, 3, 3)):
            crop = b"".join(m.data[y * w + x0:y * w + x1] for y in range(y0, y1))
            self.assertEqual(scanjudge._normalise_box(m, x0, y0, x1, y1),
                             classify.normalise(InkMask(crop, x1 - x0, y1 - y0)), (x0, y0, x1, y1))
        self.assertIsNotNone(scanjudge._CLIBS["libshape.so", "shape_normalise"])

    def test_cell_profile_counts_every_pixel(self):
        rnd = random.Random(3)
        for _ in range(200):
            W, H = rnd.randint(1, 30), rnd.randint(1, 12)
            grid = bytes(rnd.choice([0, 0, 255]) for _ in range(W * H))
            cells = [sorted(rnd.sample(range(W), rnd.randint(1, min(W, 5)))) for _ in range(rnd.randint(1, 8))]
            cells.append([0, 0])                          # a column twice in one cell: a rendered column stretched
            got = scanjudge.cell_profile(grid, W, H, cells)
            for cell, g in zip(cells, got):
                ys = [y for x in cell for y in range(H) if grid[y * W + x]]
                want = (len(ys) / (len(cell) * H), min(ys) / H, max(ys) / H) if ys else (0.0, -1.0, -1.0)
                self.assertEqual(g, want)

    def test_a_detached_piece_labels_nothing(self):
        # an i's dot labelled "i" stood nearest to every period on ibm50's correct displays (". i", the commonest false
        # shape pair); sizes from a 10 pt line at 300 dpi: i stem 7 x 22 px, dot 7 x 7, period 7 x 7, = bars 30 x 4
        glyphs = [("i", 0, 0, 8, 31, "cmr10"), (".", 20, 24, 28, 31, "cmr10"), ("=", 40, 10, 71, 24, "cmr10")]
        stem, dot, period = (0, 9, 7, 31), (0, 0, 7, 7), (20, 24, 27, 31)
        bar1, bar2 = (40, 10, 70, 13), (40, 19, 70, 23)
        main = scanjudge.main_bodies(glyphs, [dot, stem, period, bar1, bar2])
        self.assertEqual(main, {id(stem), id(period)})   # the i's stem and a one-piece character label
        self.assertEqual(scanjudge.main_bodies(glyphs, []), set())


class ScanShapeNearest(unittest.TestCase):
    """scanjudge._shape_nearest, the shape test's 1-NN in a vantage-point tree, by its edge cases (ALGORITHM.md;
    drillgroup contracts/code-doctrine.md section 3: table lookup, geometry with a threshold). Each was first seen red
    on the planted fault named beside it; _shape_nearest_scan, the full scan, is the oracle"""
    B0, B1, B5 = 0, 0b1, 0b11111                     # Hamming 1 and 5 from B0

    def walk(self, rows):
        """rows: (id, character, bitmap, aspect, band) -> the walk's pairs, checked equal to the scan's"""
        lab = [r[0] for r in rows]
        said = {r[0]: {r[1]} for r in rows}
        feat = {r[0]: (r[2], r[3]) for r in rows}
        bandof = {r[0]: r[4] for r in rows}
        got = scanjudge._shape_nearest(lab, feat, bandof, said)
        self.assertEqual(got, scanjudge._shape_nearest_scan(lab, feat, bandof, said))
        return got

    def test_a_character_set_once_is_not_judged(self):
        # fault: the `reach < 2` skip removed (1, set once, is paired with its nearest)
        self.assertEqual(self.walk([(1, "a", self.B0, 1.0, 10), (2, "b", self.B0, 1.0, 10), (3, "b", self.B1, 1.0, 10)]),
                         [(2, 1)])

    def test_the_lowest_id_other_than_the_query_at_one_aspect(self):
        # 3 and 5 share bitmap and aspect: 3's nearest is 5, never itself. fault: `ids[t][0]` taken whatever it is
        rows = [(3, "x", self.B0, 1.0, 10), (5, "y", self.B0, 1.0, 10), (7, "x", self.B1, 1.0, 10), (9, "y", self.B5, 2.0, 10)]
        self.assertIn((3, 5), self.walk(rows))

    def test_equal_distances_on_both_sides_fall_to_the_lower_id(self):
        # 2 below and 4 above the query's aspect, both 10 away: 2. fault: the aspect below (k - 1) not looked at
        rows = [(6, "x", self.B0, 1.0, 10), (2, "y", self.B0, 0.5, 10), (4, "y", self.B0, 1.5, 10), (8, "x", self.B0, 2.0, 10)]
        self.assertIn((6, 2), self.walk(rows))

    def test_the_query_alone_at_its_aspect_looks_past_it(self):
        # 1 stands alone at its aspect, the lowest: its nearest is one aspect further up (k + 1). faults: k + 1 not
        # looked at (no candidate at all, a crash); its bound `t < len(asps)` dropped (1 at the last aspect: a crash)
        rows = [(1, "x", self.B0, 1.0, 10), (2, "y", self.B0, 1.5, 10), (3, "x", self.B0, 3.0, 10)]
        self.assertIn((1, 2), self.walk(rows))
        rows = [(1, "x", self.B0, 3.0, 10), (2, "y", self.B0, 2.5, 10), (3, "x", self.B0, 1.0, 10)]
        self.assertIn((1, 2), self.walk(rows))

    def test_the_band_below_is_a_candidate(self):
        # the nearest stands one size band below. fault: the bands (b - 1, b, b + 1) -> (b, b + 1)
        rows = [(1, "x", self.B0, 1.0, 10), (2, "y", self.B0, 1.0, 9), (3, "x", self.B1, 1.0, 10), (4, "y", self.B5, 1.0, 9)]
        self.assertIn((1, 2), self.walk(rows))

    def test_a_nearest_at_exactly_the_bound_is_still_visited(self):
        # 11 is 5 away by aspect in the query's own bitmap; 3 is 5 away by Hamming alone, with the lower id: 3.
        # fault: a bitmap is left at `h >= best` (B5 is not visited, 11 wins)
        rows = [(10, "x", self.B0, 1.0, 10), (11, "y", self.B0, 1.25, 10), (3, "y", self.B5, 1.0, 10), (12, "x", self.B0, 2.0, 10)]
        self.assertIn((10, 3), self.walk(rows))

    def test_an_own_character_at_exactly_the_nearest_distance_is_no_finding(self):
        # 2 ("y") and 3 ("x", the query's own) both 1 away from 1; 2 has the lower id, so it is the nearest, but an own
        # character stands at that distance: no finding. fault: the own search bounded by `d < bound`
        rows = [(1, "x", self.B0, 1.0, 10), (2, "y", self.B1, 1.0, 10), (3, "x", self.B1 << 1, 1.0, 10)]
        self.assertNotIn((1, 2), self.walk(rows))

    def test_the_rank_among_the_lowest_ids_keys_the_memo(self):
        # 1 and 2 share bitmap, band and aspect: 1's nearest is 2, 2's is 1; a memo blind to the rank gives both the
        # same answer (one would be paired with itself). fault: the rank dropped from the memo key
        rows = [(1, "x", self.B0, 1.0, 10), (2, "y", self.B0, 1.0, 10), (3, "x", self.B5, 1.0, 10), (4, "y", self.B5, 1.0, 10)]
        got = self.walk(rows)
        self.assertIn((1, 2), got)
        self.assertIn((2, 1), got)

    def test_inner_nodes_prune_only_what_is_farther(self):
        # forty distinct bitmaps (inner nodes above SHAPE_LEAF): a side is skipped only when all of it is farther in
        # Hamming alone. faults: the prune at `< tau`; the inner side's bound from the outer's; a side never searched
        rnd = random.Random(7)
        for _ in range(60):
            base = [rnd.getrandbits(144) for _ in range(4)]
            bits = [b ^ (1 << rnd.randrange(144)) ^ (1 << rnd.randrange(144)) for b in base for _ in range(10)]
            self.walk([(j, rnd.choice("abcd"), rnd.choice(bits), rnd.choice([0.5, 1.0, 1.5]), rnd.randint(10, 11))
                       for j in rnd.sample(range(1000), 120)])

    def test_one_bitmap_and_random_pages_equal_the_scan(self):
        rnd = random.Random(4)
        for _ in range(400):
            n, nb = rnd.randint(1, 50), rnd.choice([1, 2, 5, 12, 40])
            bits = [rnd.getrandbits(rnd.choice([3, 8, 144])) for _ in range(nb)]
            self.walk([(j, rnd.choice("abc"), rnd.choice(bits), rnd.choice([0.5, 0.75, 1.0, rnd.random() * 2]),
                        rnd.randint(10, 13)) for j in rnd.sample(range(500), n)])


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class ScanShapeLabels(unittest.TestCase):
    """the shape test, through the judge: a part of a character labels no page ink, a whole wrong character still
    does. A semicolon's comma labelled ";" stood beside every comma of a correct line (b1d3574 printed ", ;" twice)"""

    PAGE = "Mini, iris. In this: idea; it is, vivid. Fine"

    def shapes(self, d, name, read):
        _, out = _accent_case(d, name, self.PAGE, read, route="scan")
        return [l for l in out if re.match(r"S L\d+ shape ", l)]

    def test_a_right_line_has_no_shape_finding(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-scan-labels-") as d:
            self.assertEqual(self.shapes(d, "right", self.PAGE), [])

    def test_a_wrong_letter_still_has_one(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-scan-labels-") as d:
            found = self.shapes(d, "swap", self.PAGE.replace("Fine", "Fime"))
            self.assertEqual([l.split()[3:5] for l in found], [["n", "m"]])


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class ScanMergedLetters(unittest.TestCase):
    """a page whose letters merge into blobs (stroked at 0.5 bp: 61 page components under 76 rendered letters), read
    right: no letter is invented (heldout2 NQ62459 p54, the OCR layer's right text: invented 245, 0.2507, against a
    garble built from the blobs, 0.1303)"""

    def test_right_text_on_merged_letters_invents_nothing(self):
        line = "Zhang et al. compared the eigenface approach and an elastic template matching method."
        with tempfile.TemporaryDirectory(prefix="test-judge-blob-") as d:
            res, out = _accent_case(d, "s", "\\pdfliteral direct{2 Tr 0.5 w}%s\\pdfliteral direct{0 Tr}" % line, line,
                                    route="scan")
            scan = dict(re.findall(r"(\w+) ([\d.]+)", next(ln for ln in out if ln.startswith("SCAN1 "))))
            self.assertLess(int(scan["comps"]), int(scan["rendered"]) - 10)       # the page's letters did merge
            self.assertEqual(int(scan["invented"]), 0, [ln for ln in out if " invented" in ln][:5])


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class ScanSnippetResolution(unittest.TestCase):
    """the reading's snippet at SNIP_DPI keeps the eyes of 10 pt CM: at 300 dpi the cut at 128 closed them, and a
    correct e over a scan's open one was a holes finding (board 114 US6100897A p18: 423 of MathPix's 624)"""

    def test_every_eye_is_a_hole(self):
        with tempfile.TemporaryDirectory(prefix="test-scan-dpi-") as d:
            line = "see the eel here, a cat sees"                    # 9 e and 2 a: 11 letters with an eye
            pdf, got = judge.compile_group([([line], [10.0])], "", d)
            bo = got[0][2]
            holes = lambda dpi: sum(c[4] for c in scanjudge.components(
                scanjudge.render(pdf, os.path.join(d, "r%d" % dpi), dpi=dpi)[bo], dpi))
            self.assertEqual(holes(scanjudge.SNIP_DPI), 11)
            self.assertLess(holes(scanjudge.DPI), 11)                # the reason for SNIP_DPI


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class ScanRouteSetting(unittest.TestCase):
    """judge_scan maps word by word and sets no face: a page in another font than the snippet's CM, read right"""
    LINE = JudgeScanRoute.LINE

    def scan(self, d, name, page, read, pre=""):
        _accent_case(d, name, page, read, pre)
        out = io.StringIO()
        judge.judge(os.path.join(d, name, "page.pdf"), 1, os.path.join(d, name, "r.lines.json"),
                    os.path.join(d, name, "g"), out=out, route="scan")
        return out.getvalue()

    def test_a_times_page_read_right_has_no_residual(self):
        # Times' widths drift against CM's along the line: one map for the line left 4 rendered components between
        # the page's (invented 4, missing 1: 0.0685); word by word they land on their own letters
        with tempfile.TemporaryDirectory(prefix="test-scan-times-") as d:
            text = self.scan(d, "t", self.LINE, self.LINE, "\\usepackage{times}\n")
            self.assertEqual(float(re.search(r"^SCAN1 .* residual (\S+)$", text, re.M)[1]), 0.0, text[-600:])

    def test_all_ink_under_a_line_counts(self):
        # small print in a line is outside the text-like heights (0.3-2.5 of the median), so its ink could only
        # add invented, never be missing: dropping its words scored better (lib:d8a2bb86b4e5 p2's legal lines). A
        # one-line page has all its ink under the line, so every component counts: 118 here, 94 text-like alone
        with tempfile.TemporaryDirectory(prefix="test-scan-boxed-") as d:
            tiny = "{\\fontsize{3}{3}\\selectfont all rights reserved by the company}"
            page = "Wenn also die Koefficienten gegeben sind, so findet man " + tiny + " leicht die Wurzeln."
            read = "Wenn also die Koefficienten gegeben sind, so findet man all rights reserved by the company leicht " \
                   "die Wurzeln."
            text = self.scan(d, "b", page, read)
            ink = scanjudge.components(scanjudge.render(os.path.join(d, "b", "page.pdf"), os.path.join(d, "ink"), 1)[0])
            comps = int(re.search(r"^SCAN1 .*?\bcomps (\d+)", text, re.M)[1])
            self.assertEqual(comps, len(ink))
            hs = sorted(c[3] - c[1] for c in ink)
            self.assertTrue(any(c[3] - c[1] < 0.3 * hs[len(hs) // 2] for c in ink))   # small print is there

    def test_a_line_costs_at_most_its_absence(self):
        # a line costs at most the page ink it owns, what leaving it out would cost, and one at that cap is named
        # (alex1 p21: MathPix's correct "(9.16), (9.22), (9.24) and (9.26)" line cost 29 findings, more than its
        # absence, so a reading without it scored better). Every letter swapped for one of another hole count, near
        # the line's own length: all its ink lands on the line's, none on paper (a reading twice as long runs past it
        # onto paper, which no cap holds: the next test)
        with tempfile.TemporaryDirectory(prefix="test-scan-cap-") as d:
            text = self.scan(d, "g", self.LINE, re.sub(r"[A-Za-z]", lambda m: "n" if m[0] in "abdegopqABDOPQR" else "o",
                                                       self.LINE))
            summary = re.search(r"^SCAN1 .*$", text, re.M)[0]
            self.assertIn(" invented_paper 0 ", summary)
            self.assertGreater(float(re.search(r"residual (\S+)", summary)[1]), 0.2, text[-600:])
            self.assertLessEqual(float(re.search(r"residual (\S+)", summary)[1]), 1.0)

    def test_the_cap_both_sides(self):
        # line 0 owns 0-3, line 1 owns 4-5 (and 3, first owned by line 0); 6 is no line's
        own, tl = {0: [0, 1, 2, 3], 1: [3, 4, 5]}, list(range(7))
        found = collections.Counter({0: 3, 1: 1})
        cost, capped, comps, at = scanjudge.line_cost(tl, own, [2, 6], found)
        # line 0: 3 findings + 1 lost = 4 >= its 4 components: capped at 4. Line 1: 1 < 2. Component 6: paid in full
        self.assertEqual((cost, capped, comps, at), (4 + 1 + 1, 1, 4, [(0, 4, 4)]))
        cost, capped, comps, at = scanjudge.line_cost(tl, own, [6], collections.Counter({0: 2, 1: 1}))
        self.assertEqual((cost, capped, comps, at), (2 + 1 + 1, 0, 0, []))       # below the cap: each finding paid
        cost, *_ = scanjudge.line_cost(tl, own, [], collections.Counter({0: 9, 2: 5}))
        self.assertEqual(cost, 4 + 5)                     # capped at its 4; line 2 owns nothing, so no cap holds it

    def test_invented_ink_over_paper_is_not_capped(self):
        # ink a reading draws over paper is no correct line mapped badly, so the cap does not hold it (coordinator
        # 2026-12-25: the German inspection page lib:5c28dbfedd09 p207, a 491-character junk line, 115 findings
        # charged 3). Three times the line: the line's own ink pays at most its absence, the rest is paid in full.
        # The warp keeps the font's scale for a line three times too long (SCALE_SPREAD): its first copy lands on the
        # page line, the other two on paper; squeezed onto the line, every letter was on ink and the junk unseen
        with tempfile.TemporaryDirectory(prefix="test-scan-paper-") as d:
            text = self.scan(d, "g", self.LINE, " ".join([self.LINE] * 3))
            summary = re.search(r"^SCAN1 .*$", text, re.M)[0]
            got = {k: v for k, v in zip(summary.split()[1::2], summary.split()[2::2])}
            n, paper = int(got["comps"]), int(got["invented_paper"])
            self.assertGreater(paper, n, text[-600:])            # two copies' letters, each over paper
            self.assertGreater(float(got["residual"]), paper / n)
            self.assertLessEqual(float(got["residual"]), (n + paper) / n + 1e-6)
            # an invented component's box is in page pixels, beside its line's box: an invented word's was printed in
            # snippet pixels, and an overlay drew it at the page's corner (coordinator 2026-12-25, ibm50
            # lib:1b9dcd7d2590 L26)
            pg = json.load(open(os.path.join(d, "g", "r.lines.json"), encoding="utf-8"))["pages"][0]
            r = judge.leaves(pg)[0]["region"]
            k = judge.page_size(os.path.join(d, "g", "page.pdf"), 1)[0] / pg["page_width"] * scanjudge.DPI / 72
            y0, y1 = r["top_left_y"] * k, (r["top_left_y"] + r["height"]) * k
            boxes = [[int(v) for v in ln.split()[3:7]] for ln in text.splitlines() if ln.startswith("S L0 invented ")]
            self.assertTrue(boxes, text[-600:])
            for b in boxes:
                self.assertTrue(y0 - (y1 - y0) <= (b[1] + b[3]) / 2 <= y1 + (y1 - y0), (b, y0, y1))

    def test_over_paper_both_sides(self):
        A = [(10, 10, 20, 20, 0), (40, 10, 50, 20, 0)]                 # a letter, and a picture's speck
        self.assertTrue(scanjudge.over_paper(A, (60, 10, 70, 20), {1}))   # over nothing
        self.assertTrue(scanjudge.over_paper(A, (38, 8, 52, 22), {1}))    # over picture ink only
        self.assertFalse(scanjudge.over_paper(A, (12, 12, 18, 18), {1}))  # over text ink
        self.assertFalse(scanjudge.over_paper(A, (15, 8, 45, 22), {1}))   # over both

    def test_a_line_tex_cannot_set_is_not_measured(self):
        # CN208060706U p3: 37 of 39 lines Chinese, which pdflatex drops; their ink was missing, so a reading garbled
        # into Latin scored better than the right one. Now such a line is UNSETTABLE, and a page mostly so is NOT_RUN
        with tempfile.TemporaryDirectory(prefix="test-scan-cjk-") as d:
            text = self.scan(d, "c", self.LINE, "\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341")
            self.assertIn("N L0 UNSETTABLE", text)
            self.assertIn("STATUS UNSETTABLE", text)
            self.assertIn("residual NOT_RUN", text)
            self.assertIn("STATUS OK", self.scan(d, "l", self.LINE, self.LINE))

    def test_a_face_is_not_set(self):
        with tempfile.TemporaryDirectory(prefix="test-scan-face-") as d:
            self.scan(d, "f", "\\textit{" + self.LINE + "}", "\\textit{" + self.LINE + "}")
            tex = open(os.path.join(d, "f", "g", "lines.tex"), encoding="utf-8").read()
            self.assertIn("Koefficienten", tex)
            self.assertNotIn("\\textit", tex.split("\\begin{document}")[1])


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class JudgePdflatexNeverHangs(unittest.TestCase):
    """a line holding \\end{document} made pdflatex spin without end (found testing the scan route, 2026-11-21): it is
    stripped; and whatever else makes a run loop, the run times out and no line of the group is trusted"""

    def test_end_document_in_a_line(self):
        self.assertNotIn("document", judge.latex_text("Wenn also }\\end{document} x \\begin {document}"))
        with tempfile.TemporaryDirectory(prefix="test-judge-hang-") as d:
            t0 = time.monotonic()
            pdf, got = judge.compile_group([(["Wenn also }\\end{document}", "und so weiter"], [10.0, 10.0])], "", d)
            self.assertLess(time.monotonic() - t0, 60)
            self.assertTrue(os.path.exists(pdf))
            self.assertNotIn(1, got[0][0])                                  # the plain line is set

    def test_timeout_fails_every_line(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-timeout-") as d:
            keep = judge.PDFLATEX_TIMEOUT
            judge.PDFLATEX_TIMEOUT = 0.01
            try:
                pdf, got = judge.compile_group([(["one", "two"], [10.0, 10.0])], "", d)
            finally:
                judge.PDFLATEX_TIMEOUT = keep
            self.assertEqual(got[0][0], {0: "pdflatex timed out", 1: "pdflatex timed out"})
            self.assertFalse(os.path.exists(pdf))


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class JudgeTexErrors(unittest.TestCase):
    """every LaTeX error a job's compile met is kept (`TexErrors.log`), its own lines' and the group's: a reading set
    through a preamble error reads OK, and no kept file said so (eqlists 2002.06055 p230). rects.out shows them"""

    def test_a_lines_own_error_and_the_groups(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-texerr-") as d:
            _, got = judge.compile_group([(["one", "two"], [10.0, 10.0]), (["\\nosuchmacro x", "four"], [10.0, 10.0])],
                                         "", d)
            self.assertEqual(got[0][0].log, [], "a clean job")
            self.assertEqual(got[1][0].log, ["L0 ! Undefined control sequence. \\nosuchmacro"])
            self.assertIn(0, got[1][0])
            _, got = judge.compile_group([(["one"], [10.0]), (["two"], [10.0])], "\\nosuchpreamble", d)
            self.assertEqual(got[0][0], {}, "set through it")
            for f, _, _ in got:
                self.assertEqual(f.log, ["group ! Undefined control sequence. \\nosuchpreamble"])

    def test_an_undefined_command_is_named(self):
        """in a macro and in an argument too; a command that is defined, or an error of another kind, is not"""
        pre = "\\newcommand{\\wrapper}[1]{a\\nosuchinner b#1}"
        with tempfile.TemporaryDirectory(prefix="test-judge-texerr-") as d:
            texts = ["$\\wrapper{c}$", "$\\frac{\\nosuchtop}{2}$ and more", "$a_b_c$", "$\\nosuchone+\\nosuchtwo$"]
            _, got = judge.compile_group([(texts, [10.0] * 4)], pre, d)
        self.assertEqual({i: e for i, e in got[0][0].items()},
                         {0: "Undefined control sequence. \\nosuchinner", 1: "Undefined control sequence. \\nosuchtop",
                          2: "Double subscript.", 3: "Undefined control sequence. \\nosuchone"})
        self.assertIn("L3 ! Undefined control sequence. \\nosuchtwo", got[0][0].log)

    def test_rects_column(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-texerr-") as d:
            jo = os.path.join(d, "judge.out")
            with open(jo, "w") as fh:
                fh.write("# page 1\nTEXERR group ! Undefined control sequence.\nTEXERR L0 ! Package pgfkeys Error: "
                         "I do not know the key '/tikz/0cell'\nN L0 NOT_COMPILED x 1 2 3 4\nSTATUS NOT_COMPILED\n")
            self.assertEqual(rects.tex_errors(jo), "group ! Undefined control sequence. | L0 ! Package pgfkeys Error: "
                                                   "I do not know the key '/tikz/0cell'")
            self.assertEqual(rects.tex_errors(os.path.join(d, "none")), "")
        self.assertEqual(rects.OUT_COLS[-1], "tex_errors")


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class JudgePdflatexStopped(unittest.TestCase):
    """a pdflatex pass that stops before its end under load (board147 lib:fe56cd934435 p56, gemma4, scan route: its
    last pass wrote 4 log lines and no PDF) left the previous pass's lines.pdf, which lacked the fonts' page, to be read
    as if it had it: every line one page off, 0.0796 -> 0.5819. Such a pass is run again; a run that never finishes
    fails every line, and no stale PDF is left"""

    def run_with(self, stop):
        real, calls = judge.subprocess.run, []

        def run(args, *a, **k):
            if args and args[0] == "pdflatex":
                calls.append(1)
                if stop(len(calls)):                 # what a killed pdflatex leaves: its log begun, no PDF written
                    with open(os.path.join(k["cwd"], "lines.log"), "w") as fh:
                        fh.write("This is pdfTeX\nentering extended mode\n**lines.tex\n(./lines.tex")
                    return subprocess.CompletedProcess(args, -9, b"", b"")
            return real(args, *a, **k)
        judge.subprocess.run = run
        try:
            with tempfile.TemporaryDirectory(prefix="test-judge-stopped-") as d:
                pdf, got = judge.compile_group([(["one $\\alpha$", "two"], [10.0, 10.0])], "", d)
                pages = None
                if os.path.exists(pdf):
                    info = real(["pdfinfo", pdf], capture_output=True, text=True).stdout
                    pages = int(re.search(r"Pages:\s+(\d+)", info)[1])
                return pages, got, len(calls)
        finally:
            judge.subprocess.run = real

    def test_a_stopped_pass_is_run_again(self):
        pages, got, calls = self.run_with(lambda n: n == 1)            # the group's one pass (judge.HOLD)
        self.assertEqual(got[0][0], {})
        self.assertEqual(pages, got[0][2] + 2, "the fonts' page, then the two lines")
        self.assertEqual(got[0][2], 1)
        self.assertEqual(calls, 2, "run again, once")

    def test_an_error_names_no_line_of_the_generated_file(self):
        # TeX's "all text was ignored after line 18" counts lines.tex, which moves with the judge's own preamble
        # (judge.HOLD_FIRST: 18 -> 19 on held-out lib:bd92b1f3ff42 p196): the error is told without the number
        with tempfile.TemporaryDirectory(prefix="test-judge-afterline-") as d:
            pdf, got = judge.compile_group([(["\\iffalse one", "two"], [10.0, 10.0])], "", d)
            with open(os.path.join(d, "lines.log"), encoding="utf-8", errors="replace") as fh:
                self.assertRegex(fh.read(), r"ignored after line \d+", "the fixture: TeX names a line")
            said = [e for e in got[0][0].log if "ignored after" in e]
            self.assertTrue(said, got[0][0].log)
            self.assertFalse([e for e in said if re.search(r"line \d", e)], said)

    def test_a_run_ended_by_tex_is_finished(self):
        # heldout147 lib:bd92b1f3ff42 p196, MathPix: 100 errors end the run with no PDF ("Fatal error occurred"),
        # a run TeX finished: its error's line is set aside and the others are set, as before a71f371
        with tempfile.TemporaryDirectory(prefix="test-judge-fatal-") as d:
            pdf, got = judge.compile_group([(["\\nosuchmacro " * 120], [10.0]), (["und so weiter"], [10.0])], "", d)
            self.assertEqual(set(got[0][0]), {0})
            self.assertNotIn("stopped", got[0][0][0])
            self.assertEqual(got[1][0], {})
            self.assertTrue(os.path.exists(pdf))

    def test_a_run_killed_every_time_is_no_error_of_the_lines(self):
        with self.assertRaisesRegex(judge.tool.ToolDied, "pdflatex killed by SIGKILL"):
            self.run_with(lambda n: n >= 1)


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class NoCopy(unittest.TestCase):
    """the fonts a stand-in page's shape findings are not charged in (judge.no_copy)"""

    def test_maths_fonts_without_a_copy(self):
        for f in ("EHDNFG+STIXTwoMath", "STIXMath-Regular", "XITSMath", "TeXGyreTermesMath-Regular", "LibertinusMath-Regular",
                  "EHDMFJ+STIXTwoText", "MinionPro-Regular"):
            self.assertTrue(judge.no_copy(f), f)
        for f in ("LatinModernMath-Regular", "CMMI10", "ABCDEF+CMSY7", "NimbusRomNo9L-Regu", "DejaVuSansMono", ""):
            self.assertFalse(judge.no_copy(f), f)

    def test_a_maths_letter_s_cut_code_is_made_whole(self):
        f = "ABCDEF+STIXMath-Italic"
        self.assertEqual(judge.whole_code("&#xd452;", f), "e")
        self.assertEqual(judge.whole_code("&#xd70e;", f), "&#x3c3;")
        self.assertEqual(judge.whole_code("&#xd452;", "NotoSansCJKkr-Regular"), "&#xd452;")      # a Korean page's own
        self.assertEqual(judge.whole_code("e", f), "e")

    def test_a_wrong_sign_there_is_still_charged(self):
        self.assertEqual(judge.finding("+", "+", "x", "-", 1), "")
        self.assertEqual(judge.finding("+", "=", "x", "-", 1, trusted=True), "glyph")


class StruckTerms(unittest.TestCase):
    """\\cancel is set, not drawn as the display's source text (judge.needs_preamble; 0108158_page07)"""

    def test_the_package_comes_with_the_command(self):
        doc = lambda t, **k: dict({"pages": [{"lines": [{"type": "math", "text": t}]}]}, **k)
        self.assertEqual(judge.needs_preamble(doc("\\[ \\cancel{D} \\psi = 0 \\]")), judge.CANCEL_PRE)
        self.assertEqual(judge.needs_preamble(doc("\\[ \\bcancel{x} \\]", needs=["bbm"])), judge.CANCEL_PRE + "\n\\usepackage{bbm}")
        self.assertEqual(judge.needs_preamble(doc("we cancel the term \\cancelled")), "")
        self.assertEqual(judge.needs_preamble({"pages": [{"lines": [{"type": "text", "text": None}]}]}), "")


class ScaledMaths(unittest.TestCase):
    """maths the page prints scaled is set in the page's own design at that size (judge.scaled_maths), and a page's text
    family is its letters', not its maths digits' (judge.font_preamble); 845e91831319 p10"""

    @staticmethod
    def glyphs(font, size, n):
        return [("1", 0, 0, 0, 0, 0, 0, "ABCDEF+" + font, size)] * n

    def test_a_shrunk_table_keeps_its_designs(self):
        tex = judge.scaled_maths(self.glyphs("CMMI10", 7.237, 5) + self.glyphs("CMR7", 5.066, 5))
        self.assertIn("<7.214-7.314>cmmi10", tex)
        self.assertIn("<5.035-5.135>cmr7", tex)
        self.assertIn("<7.314-8.000>cmmi7", tex)                # every other size keeps LaTeX's design
        self.assertNotIn("cmsy", tex)

    def test_designs_at_their_own_sizes_declare_nothing(self):
        for font, size in (("CMMI10", 9.963), ("CMR7", 6.974), ("CMSY8", 7.97), ("CMR10", 10.909), ("CMMI12", 11.955),
                           ("CMR17", 17.215)):
            self.assertEqual(judge.scaled_maths(self.glyphs(font, size, 9)), "", (font, size))
        self.assertEqual(judge.scaled_maths(self.glyphs("CMMI10", 7.237, 2)), "")      # too few to tell

    def test_a_scaled_figure_beside_scripts_of_its_size_declares_nothing(self):
        self.assertEqual(judge.scaled_maths(self.glyphs("CMR10", 6.95, 50) + self.glyphs("CMR7", 6.974, 3)), "")

    def test_a_font_name_that_is_not_utf8(self):
        r = tool.run(["printf", "F\\270nt"], capture_output=True, text=True)       # c494660bfae1 p2: UnicodeDecodeError
        self.assertEqual(r.stdout, "F\ufffdnt")

    def test_the_letters_name_the_text_family(self):
        page = lambda cmr: ('<page><font name="DejaVuSerif" size="7">' + '<char c="a"/>' * 20 + '</font><font name="CMR10" size="7">'
                            + "".join('<char c="%s"/>' % c for c in cmr) + "</font></page>")
        with mock.patch.object(judge, "stext", lambda *a: page("0123456789=+()" * 3)):
            self.assertEqual(judge.font_preamble("x.pdf", 1)[0], "dejavuserif")
        with mock.patch.object(judge, "stext", lambda *a: page("words" * 9)):
            self.assertEqual(judge.font_preamble("x.pdf", 1)[0], "cm")


class JudgeMathsDigitsReadAsText(unittest.TestCase):
    """numbers the author typed as maths on a Times page ($15$ cases, board 0864 p4) and a reading wrote as text: the
    same digits in another face, style findings, never glyph findings"""

    def test_maths_digits_are_style(self):
        self.assertTrue(judge.maths_digit("7", "7", "ABCDEF+CMR10", "NimbusRomNo9L-Regu", "times"))
        self.assertFalse(judge.maths_digit("7", "7", "CMR10", "CMR10", "times"))       # set as maths on both sides
        self.assertFalse(judge.maths_digit("7", "7", "CMR10", "NimbusRomNo9L-Regu", "cm"))   # a CM page: text too
        self.assertFalse(judge.maths_digit("a", "a", "CMR10", "NimbusRomNo9L-Regu", "times"))

    def test_text_digits_read_as_maths_are_style(self):
        f = judge.text_digit
        self.assertTrue(f("7", "7", "ABCDEF+NimbusRomNo9L-Regu", "CMR10", "times"))
        self.assertTrue(f(".", ".", "DejaVuSerif", "CMMI10", "dejavuserif"))           # TeX's maths point is CMMI's
        self.assertFalse(f("7", "1", "NimbusRomNo9L-Regu", "CMR10", "times"))          # another digit stays charged
        self.assertFalse(f("7", "7", "CMR10", "CMR10", "times"))
        self.assertFalse(f("7", "7", "NimbusRomNo9L-Regu", "NimbusRomNo9L-Regu", "times"))
        self.assertFalse(f("7", "7", "NimbusRomNo9L-Regu", "CMR10", "cm"))             # on a CM page the face is the reading's
        self.assertFalse(f("a", "a", "NimbusRomNo9L-Regu", "CMR10", "times"))
        with tempfile.TemporaryDirectory(prefix="test-judge-mdig-") as d:
            line = "In particular, $15$ cases have at least a factor of $2$ and $760$ more."
            _accent_case(d, "m", line, "In particular, 15 cases have at least a factor of 2 and 760 more.",
                         "\\usepackage{times}\n")
            out = io.StringIO()
            res = judge.judge(os.path.join(d, "m", "page.pdf"), 1, os.path.join(d, "m", "r.lines.json"),
                              os.path.join(d, "m", "g"), out=out, route="glyph", setter=False)
            digits = [ln.split() for ln in out.getvalue().splitlines() if ln.startswith("G ") and ln.split()[2].isdigit()]
            self.assertEqual(len(digits), 6)
            self.assertTrue(all(g[9] == "x" and g[10] == "-" for g in digits), digits)
            self.assertEqual(res["glyph"], 0, [g for g in digits if g[8] == "1"])


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class JudgeMsbmHbar(unittest.TestCase):
    """a page whose \\hbar is MSBM's planckover2pi (amsfonts) is judged with that \\hbar, whatever package defines its
    own: mathptmx's is a macron over h (board lib:3fe71b4ef018 p328: 6 page glyphs and 6 macrons unpaired)"""

    def names(self, d, pre):
        _, got = judge.compile_group([(["$x\\hbar y$"], [10.0])], pre, d)
        return re.findall(r'glyph="([^"]*)"', judge.trace_text(os.path.join(d, "lines.pdf"), got[0][2] + 1, got[0][2] + 1))

    def test_hbar(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-hbar-") as d:
            os.makedirs(os.path.join(d, "a"))
            os.makedirs(os.path.join(d, "b"))
            self.assertIn("macron", self.names(os.path.join(d, "a"), "\\usepackage{mathptmx}"))     # the defect
            got = self.names(os.path.join(d, "b"), "\\usepackage{mathptmx}\n" + judge.MSBM_HBAR)
            self.assertIn("planckover2pi1", got)
            self.assertNotIn("macron", got)
            for name, page, want in (("m", "Planck: $E = \\hbar\\omega$ here.", True),
                                     ("n", "Planck: $E = h\\omega$ here.", False)):
                _accent_case(d, name, page, "Planck: \\(E = \\hbar\\omega\\) here.", "\\usepackage{amsfonts}\n")
                judge.judge(os.path.join(d, name, "page.pdf"), 1, os.path.join(d, name, "r.lines.json"),
                            os.path.join(d, name, "g"), out=io.StringIO(), route="glyph", setter=False)
                with open(os.path.join(d, name, "g", "lines.tex")) as fh:
                    self.assertEqual(judge.MSBM_HBAR in fh.read(), want, name)


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class JudgeAmsRestore(unittest.TestCase):
    """readings are amssymb LaTeX (D-17): after a page's maths package, a name its aliases set in another name's glyph
    draws its amssymb shape again (AMS_RESTORE). mathabx's \\leq is its slanted "A4: a page's flat \\varleq "A8 read
    \\leq was a glyph finding (pdfreader-fb, 0d07a4c8-12: 14 of them)"""

    def glyphs(self, d, pre, lines):
        os.makedirs(d)
        _, got = judge.compile_group([([x], [10.0]) for x in lines], pre, d)
        return [re.findall(r'(?:font|glyph)="([^"]*)"', judge.trace_text(os.path.join(d, "lines.pdf"), g[2] + 1,
                                                                          g[2] + 1))[:2] for g in got]

    def test_each_name_draws_its_amssymb_shape(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-amsr-") as d:
            mx = r"\usepackage{mathabx}"
            for name, want in (("leq", "varleq"), ("le", "varleq"), ("geq", "vargeq"), ("ge", "vargeq"),
                               ("nleq", "nvarleq"), ("ngeq", "nvargeq"), ("nleqslant", "nleqslant")):
                g = self.glyphs(os.path.join(d, "x" + name), mx + "\n" + judge.AMS_RESTORE[mx],
                                ["$\\%s$" % name, "$\\%s$" % want])
                self.assertEqual(g[0], g[1], name)
                self.assertRegex(g[0][0], r"matha10$", name)
            for name, slanted in (("leq", "leqslant"), ("geq", "geqslant")):
                a = self.glyphs(os.path.join(d, "z" + name), mx, ["$\\%s$" % name, "$\\%s$" % slanted])
                self.assertEqual(a[0], a[1], "mathabx alone: one glyph for both, the defect")
                b = self.glyphs(os.path.join(d, "w" + name), mx + "\n" + judge.AMS_RESTORE[mx],
                                ["$\\%s$" % name, "$\\%s$" % slanted, "$\\var%s$" % name])
                self.assertNotEqual(b[0], b[1], name)
                self.assertEqual(b[0], b[2], name)
            for pk in (r"\usepackage{fdsymbol}", r"\usepackage{MnSymbol}"):
                names = [n for n, _ in judge.AMS_VERT] + (["lneq", "gneq", "precneqq", "succneqq"] if "Mn" in pk else [])
                ams = self.glyphs(os.path.join(d, "ams" + pk[12:-1]), "", ["$\\%s$" % n for n in names])
                got = self.glyphs(os.path.join(d, "pk" + pk[12:-1]), pk + "\n" + judge.AMS_RESTORE[pk],
                                  ["$\\%s$" % n for n in names])
                for n, a, g in zip(names, ams, got):
                    self.assertEqual([re.sub(r"^[A-Z]{6}\+", "", x) for x in g],
                                     [re.sub(r"^[A-Z]{6}\+", "", x) for x in a], (pk, n))
            ev = r"\usepackage{eulervm}"
            got = self.glyphs(os.path.join(d, "ev"), ev + "\n" + judge.AMS_RESTORE[ev],
                              ["$\\varrho$", "$\\varsigma$", "$\\varGamma$", "$\\rho$"])
            self.assertTrue(all(re.search(r"CMMI10$", g[0]) for g in got[:3]), got)
            self.assertTrue(re.search(r"EURM10$", got[3][0]), got)

    def test_mathabx_page_read_in_amssymb_names(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-amsp-") as d:
            mx = "\\usepackage{mathabx}\n"
            for name, page, read, want in (
                    ("flat", "Let $a \\varleq b \\varleq c$ hold.", "Let \\(a \\leq b \\leq c\\) hold.", 0),
                    ("slanted", "Let $a \\leq b \\leq c$ hold.", "Let \\(a \\leqslant b \\leqslant c\\) hold.", 0),
                    ("wrong", "Let $a \\varleq b \\varleq c$ hold.", "Let \\(a \\leqslant b \\leqslant c\\) hold.", 2)):
                _accent_case(d, name, page, read, mx)
                res = judge.judge(os.path.join(d, name, "page.pdf"), 1, os.path.join(d, name, "r.lines.json"),
                                  os.path.join(d, name, "g"), out=io.StringIO(), route="glyph", setter=False)
                with open(os.path.join(d, name, "g", "lines.tex")) as fh:
                    self.assertIn(judge.AMS_RESTORE[mx.strip()], fh.read(), name)
                self.assertEqual(res["glyph"], want, name)


class RepairByPosition(unittest.TestCase):
    """the sequence pairing's leftovers matched again by character and place along the line (board
    lib:3fe71b4ef018 p328 L1: a fraction's numerator and denominator interleave differently on the two sides)"""

    def c(self, ch, x):
        return (ch, x, 0.0, x, 0.0, x + 1, 1.0, "F", 10.0)

    def test_repair(self):
        a = [self.c("M", 0), self.c("*", 10), self.c("2", 11), self.c("c", 20)]
        b = [self.c("M", 0), self.c("2", 10.7), self.c("*", 10.2), self.c("c", 20)]   # read in another x order
        pairs = [(a[0], b[0]), (a[1], b[1]), (a[3], b[3])]                   # * paired with 2, as difflib left it
        got, ua, ub = judge.repair(pairs, [a[2]], [b[2]], a, b)
        self.assertEqual(sorted((p[0][0], p[1][0]) for p in got), [("*", "*"), ("2", "2"), ("M", "M"), ("c", "c")])
        self.assertEqual((ua, ub), ([], []))
        far = [self.c("M", 0), self.c("*", 10), self.c("c", 20)]           # an equal character too far away stays
        got, ua, ub = judge.repair([(a[0], b[0])], [a[1]], [self.c("*", 19)], a, b + [self.c("*", 19)])
        self.assertEqual((len(got), len(ua), len(ub)), (1, 1, 1))
        same = [(a[0], b[0]), (a[3], b[3])]                                  # pairs of equal characters untouched
        self.assertEqual(judge.repair(same, [], [], a, b)[0], same)


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class JudgeBarBaselineOutsideFractions(unittest.TestCase):
    """the baseline a rendered bar moves by is taken outside every fraction: a display whose numerator holds most of
    its glyphs (board lib:3fe71b4ef018 p328 L20) put the bar by the numerator's offset, 14 px low there"""

    def test_numerator_heavy_display(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-numbar-") as d:
            page = "$\\displaystyle A = \\tfrac{abcdefghijklmnop + qrstuvw}{x + y}$"
            read = "\\[ A = \\frac{abcdefghijklmnop + qrstuvw}{x + y} \\]"
            _accent_case(d, "n", page, read, "\\usepackage{amsmath}\n", typ="math")
            out = io.StringIO()
            res = judge.judge(os.path.join(d, "n", "page.pdf"), 1, os.path.join(d, "n", "r.lines.json"),
                              os.path.join(d, "n", "g"), out=out, route="glyph", setter=False)
            rl = [ln for ln in out.getvalue().splitlines() if ln[:2] == "R "]
            self.assertEqual(res["rules_a"], 1, rl)
            self.assertEqual(res["rules_missing"], 0, rl)                     # the page's bar is met
            long = [r for r in rl if r.split()[2] == "invented" and int(r.split()[5]) - int(r.split()[3]) > 40]
            self.assertEqual(long, [])                                        # and no rendered bar is left over

    def test_prose_is_not_repaired(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-prose-") as d:
            rest = " cat sat on a mat with care and then it went off to find another quiet place to rest"
            _accent_case(d, "p", "the" + rest, "teh" + rest)          # long: 3 % of it is wider than a letter
            out = io.StringIO()
            judge.judge(os.path.join(d, "p", "page.pdf"), 1, os.path.join(d, "p", "r.lines.json"),
                        os.path.join(d, "p", "g"), out=out, route="glyph", setter=False)
            text = out.getvalue()
            self.assertIn("U L0 A e", text)                                    # the swap stays visible: the e is
            self.assertIn("U L0 B e", text)                                    # not matched again on a prose line


class CodeLineUnit(unittest.TestCase):
    """a code line is the characters it is (board RE4B-DE p559)"""

    def test_code_tex(self):
        self.assertEqual(judge.code_tex("@V$qp14 a_b"), "@V\\char36{}qp14 a\\char95{}b")
        self.assertEqual(judge.code_tex("\\texttt{x\\_y$z}"), "\\texttt{x\\char95{}y\\char36{}z}")
        self.assertEqual(judge.line_tex({"type": "code", "text": "a%b"}), "a\\char37{}b")
        # LaTeX in a code-typed line stays LaTeX (board lib:d68e0271bd4d p334's table rows)
        for t in ("\\texttt{idt} 130 RT \\texttt{style,}", "\\textbf{m:math} 114 – $\\langle$CMel$\\rangle$+"):
            self.assertEqual(judge.code_tex(t), t)
        self.assertEqual(judge.code_tex("hint 209 QUIZ xml:id, style, + CMP*"), "hint 209 QUIZ xml:id, style, + CMP*")
        self.assertEqual(judge.line_tex({"type": "text", "text": "a $x$ b"}), "a $x$ b")     # text lines unchanged


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class JudgeDejaVuCodePage(unittest.TestCase):
    """a page wholly in DejaVu Sans, with a code line in DejaVu Sans Mono holding a $ (board RE4B-DE p559: STATUS
    FONT_UNMAPPED in both columns; then six code lines did not compile)"""

    def test_dejavu_page_code_line(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-dejavu-") as d:
            pre = "\\usepackage{DejaVuSans}\\usepackage{DejaVuSansMono}\\renewcommand{\\familydefault}{\\sfdefault}\n"
            _accent_case(d, "c", "Symbole: \\texttt{@TModule@ValidWindow\\$qp14TWindowsObject}",    # sans words vote
                         "Symbole: @TModule@ValidWindow$qp14TWindowsObject", pre, typ="code")    # the family
            pdf = os.path.join(d, "c", "page.pdf")
            self.assertEqual(judge.font_preamble(pdf, 1)[0], "dejavusans")
            out = io.StringIO()
            res = judge.judge(pdf, 1, os.path.join(d, "c", "r.lines.json"), os.path.join(d, "c", "g"), out=out,
                              route="glyph", setter=False)
            self.assertEqual((res["not_compiled"], res["unpaired_A"], res["unpaired_B"], res["glyph"]), (0, 0, 0, 0),
                             out.getvalue()[-1200:])


class LigatureLetterOrder(unittest.TestCase):
    """mutool's later letter of a ligature is a zero-width character at the glyph's right edge, which can lie past
    the next letter's origin (board35 lib:c57ac038ae5f p293: "find", the fi's i at 186.12459, the n at 186.10567):
    it is moved inside the ligature's advance, so it sorts before the next letter"""

    def test_fi_sorts_before_the_next_letter(self):
        f = ("f", 180.58539, 145.4, 180.58539, 138.0, 186.12459, 146.0, "Times-Roman", 9.963)
        i = ("i", 186.12459, 145.4, 186.12459, 140.0, 186.12459, 146.0, "Times-Roman", 9.963)
        n = ("n", 186.10567, 145.4, 186.10567, 140.0, 191.14575, 146.0, "Times-Roman", 9.963)
        d = ("d", 191.14575, 145.4, 191.14575, 138.0, 196.1, 146.0, "Times-Roman", 9.963)
        self.assertEqual("".join(c[0] for c in sorted([f, i, n, d], key=lambda c: c[1])), "fnid")   # the defect
        got = judge.spelled([f, i, n, d], [])
        self.assertEqual("".join(c[0] for c in sorted(got, key=lambda c: c[1])), "find")
        self.assertEqual([c[1] for c in got if c[0] != "i"], [f[1], n[1], d[1]])       # the others stay put
        self.assertTrue(f[1] < got[1][1] < n[1], got[1])


class VariantLetterUnit(unittest.TestCase):
    """a Latin letter drawn by a glyph named for another script (board 115 1805.01788 p3 L100: Libertine's italic g,
    glyph afii10069.ital, ToUnicode U+0434)"""

    def test_libertine_italic_g(self):
        # (char, x, y, quad.., font, size) and the trace's (unicode, glyph name, x, y): p3 L100's g at its origin
        de = ("&#x434;", 457.9, 704.7, 457.9, 697.0, 462.6, 707.0, "GMLQBI+LinLibertineI", 8.966)
        o = ("o", 454.1, 704.7, 454.1, 697.0, 458.4, 704.9, "GMLQBI+LinLibertineI", 8.966)
        tr = [("&#x434;", "afii10069.ital", 457.9, 704.7), ("o", "o", 454.1, 704.7)]
        self.assertEqual([c[0] for c in judge.variant_letters([o, de], tr)], ["o", "g"])
        cyr = de[:7] + ("ABCDEF+LinLibertineO", 8.966)              # an upright face: de stays de
        self.assertEqual(judge.variant_letters([cyr], tr)[0][0], "&#x434;")
        self.assertEqual(judge.variant_letters([de], [("&#x434;", "afii10069", 457.9, 704.7)])[0][0], "&#x434;")


class ShapeConsistencyUnit(unittest.TestCase):
    """the BLIND indicator: a label the page's own shapes contradict (fe56 p56: ours' l/t/1 for broken italic i)"""

    def test_a_label_its_lookalikes_do_not_share(self):
        from inkdrill.raster import InkMask
        W, H = 200, 40
        px = bytearray(W * H)
        A = []
        def put(x0, rows):                       # a 10 x 24 glyph from rows of '#'
            for y, row in enumerate(rows):
                for x, ch in enumerate(row):
                    if ch == "#":
                        px[(8 + y) * W + x0 + x] = 0xFF
            A.append((x0, 8, x0 + 10, 32, 0))
        bar = ["....##...."] * 24
        ring = ["..######..", ".##....##."] + [".##....##."] * 20 + [".##....##.", "..######.."]
        for k in range(3):
            put(10 + 30 * k, bar)
        for k in range(3):
            put(100 + 30 * k, ring)
        mask = InkMask(bytes(px), W, H)
        said = {j: {"l"} for j in range(3)}
        said.update({j: {"o"} for j in range(3, 6)})
        pairs, n = scanjudge.disagreements(A, said, mask)
        self.assertEqual((pairs, n), ([], 6))
        said[3] = {"l"}                          # a ring read as l: its look-alikes are o
        pairs, n = scanjudge.disagreements(A, said, mask)
        self.assertEqual([j for j, _ in pairs], [3])
        said[0] = {"x"}                          # a character set once is not judged
        self.assertNotIn(0, [j for j, _ in scanjudge.disagreements(A, said, mask)[0]])


class UnderlineUnit(unittest.TestCase):
    """an underline under a word of tall and short letters is a page rule on either side (lib:c9daf79960c3 p68 L17)"""

    def test_underline_under_map(self):
        S = judge.S
        # as rendered at 400 dpi: \underline{Map}'s bar (1346,80)-(1474,83), touch 3; M, a, p's quads over it
        bar = [(x, y) for y in range(80, 83) for x in range(1346, 1474)]
        g = lambda ch, x0, y0, x1, y1: (ch, 0, 0, x0 / S, y0 / S, x1 / S, y1 / S, "LMRoman12-Regular", 11.96)
        ac = [g("M", 1346.3, 15.5, 1405.8, 60.9), g("a", 1405.9, 31.2, 1438.4, 61.5), g("p", 1438.4, 31.6, 1474.5, 73.8)]
        self.assertEqual(len(judge.page_rules([(bar, 3)], ac)), 1)
        far = [(x, y + 60) for x, y in bar]                                    # 60 px further down: no rule of theirs
        self.assertEqual(judge.page_rules([(far, 0)], ac), [])


class PageGlyphPieceUnit(unittest.TestCase):
    """a page glyph's own ink beyond its quad is no page rule (0864 p4 L168/L169: the rotated italic F of F^_0)"""

    def test_a_piece_joined_to_its_glyph_is_the_glyph(self):
        S = judge.S
        # as measured at 400 dpi: the piece (1806,1508)-(1815,1511), 17 px, touching covered ink on 2; F's quad
        # (1806.1,1512.4)-(1832.5,1540.4), 4.4 px under the piece's top
        piece = [(x, y) for y in range(1508, 1511) for x in range(1806, 1815)][:17]
        F = ("F", 0, 0, 1806.1 / S, 1512.4 / S, 1832.5 / S, 1540.4 / S, "CMMI7", 6.97)
        self.assertEqual(judge.not_page_glyphs([(piece, 2)], [F]), [])
        self.assertEqual(len(judge.not_page_glyphs([(piece, 0)], [F])), 1)             # free of glyph ink: a rule
        far = [(x, y - 20) for x, y in piece]                                            # 20 px off: a rule
        self.assertEqual(len(judge.not_page_glyphs([(far, 2)], [F])), 1)


class GlyphFlagUnit(unittest.TestCase):
    """the flag of one pair: solid at THRESHOLD, or another number of holes between two letters"""

    def test_holes_tell_letters_apart_not_one_letter(self):
        T = judge.THRESHOLD
        self.assertTrue(judge.glyph_flag(T, (1, 1), "e", "e"))              # solid alone, either way
        self.assertFalse(judge.glyph_flag(T - 1, (1, 1), "e", "e"))
        self.assertTrue(judge.glyph_flag(4, (1, 0), "e", "c"))              # the crossbar: solid 4 at 10 pt
        self.assertFalse(judge.glyph_flag(4, (1, 1), "e", "c"))
        # board 113 lib:3fe71b4ef018 p328 L20, as inkcmp glyphs gave it: alpha_e's e, solid 2, holes 0 and 1
        self.assertFalse(judge.glyph_flag(2, (0, 1), "e", "e"))
        self.assertFalse(judge.glyph_flag(4, None, "e", "c"))               # no hole count: solid only

    def test_a_comma_read_as_a_period(self):
        # arxiv.1808.09800v2 p2, as inkcmp glyphs gave it: the page's comma (glyph name comma) read as a period,
        # xor 15 in one piece, solid 0
        P = judge.THIN_PIECE
        self.assertTrue(judge.glyph_flag(0, (0, 0), ",", ".", True, 15))
        self.assertTrue(judge.glyph_flag(0, (0, 0), ";", ":", True, P))
        self.assertTrue(judge.glyph_flag(0, (0, 0), "&#x2c;", ".", True, P), "as the G line spells it")
        self.assertFalse(judge.glyph_flag(0, (0, 0), ",", ".", True, P - 1))
        self.assertFalse(judge.glyph_flag(0, (0, 0), ",", ".", False, 15), "the page's character not trusted")
        self.assertFalse(judge.glyph_flag(0, (0, 0), ",", ",", True, 44), "one character: the p99 noise")
        self.assertFalse(judge.glyph_flag(0, (0, 0), ",", ";", True, 15), "not a thin pair: solid decides")

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and os.path.exists(judge.INKCMP),
                         "needs " + ", ".join(TOOLS) + " and build/inkcmp")
    def test_a_displays_final_comma_read_as_a_period_is_seen(self):
        # arxiv.1808.09800v2 p2: both candidates of a display, ending in , and in ., residual 0; the page set by
        # pdflatex, its maths comma named comma in CMMI10
        page = "The scale is $\\Omega(x^{\\mu}) = \\sqrt{1+l^2/x^2},$ for every point."
        with tempfile.TemporaryDirectory(prefix="test-judge-comma-") as tmp:
            _, right = _accent_case(tmp, "right", page, page, route="glyph", setter=False)
            _, dot = _accent_case(tmp, "dot", page, page.replace(",$", ".$"), route="glyph", setter=False)
        found = lambda out: [ln for ln in out if ln.startswith("G ") and ln.split()[-1] in ("g", "s")]
        self.assertEqual(found(right), [], "the right reading: ink-exact")
        self.assertEqual([ln.split()[2:4] for ln in found(dot)], [[",", "."]], "the period for the page's comma")


class MathSizesUnit(unittest.TestCase):
    """the page's maths sizes and a formula line's size vote (board 1805.01788 p3)"""

    def glyphs(self, *spec):
        """n glyphs of a font at a size; given a base size as well, each is a script: raised a third of the base's
        size off a "(" of it just before it, as a page draws x^2 (a maths letter votes as a script only)"""
        out = []
        for font, size, n, *base in spec:
            for k in range(n):
                if base:
                    out.append(("(", 10.0 * k, 0, 0, 0, 1, 1, "BASE", base[0]))
                    out.append(("x", 10.0 * k + 0.6 * base[0], base[0] / 3, 0, 0, 1, 1, font, size))
                else:
                    out.append(("x", 0, 0, 0, 0, 1, 1, font, size))
        return out

    def test_a_glyph_a_twentieth_smaller_is_no_script(self):
        """lib:025faeafae2f p153, Courier at 9.2396 and 8.7798 bp off each other's baseline: over 1.05 times and under 5 %
        smaller, it was looked up as a raised glyph's run and stopped the judge (KeyError)"""
        def line(size, font):
            return [("(", 100.0, 50.0, 0, 0, 1, 1, "BASE", 9.239564), ("2", 105.5, 51.68, 0, 0, 1, 1, font, size)] * 20
        page = self.glyphs(("CMR10", 9.963, 300), ("CMMI7", 6.974, 26, 9.963))
        self.assertEqual(judge.math_sizes(page + line(8.779801, "Courier")), judge.math_sizes(page))

    def test_script_size_measured_from_the_maths_letters(self):
        ac = self.glyphs(("ABCDEF+LinLibertineT", 8.966, 200), ("GMLQBI+LinLibertineI", 8.966, 35),
                         ("IVFFFD+LinLibertineI7", 7.273, 49, 8.966), ("XYZ+LinLibertineT", 7.273, 30))
        self.assertEqual(judge.math_sizes(ac), r"\DeclareMathSizes{9.0000}{9.0000}{7.3}{5.5}")   # newtxmath's own
        ac += self.glyphs(("ZDIDON+LinLibertineI5", 5.479, 4, 7.273))
        self.assertEqual(judge.math_sizes(ac), r"\DeclareMathSizes{9.0000}{9.0000}{7.3}{5.5}")
        self.assertEqual(judge.math_sizes(self.glyphs(("CMR10", 9.963, 300), ("CMMI10", 9.963, 20),
                                                       ("CMMI7", 6.974, 12, 9.963))), r"\DeclareMathSizes{10.0004}{10.0004}{7}{5}")
        self.assertEqual(judge.math_sizes(self.glyphs(("CMR10", 9.963, 300), ("CMMI7", 6.974, 4, 9.963))), "")
        self.assertEqual(judge.math_sizes(self.glyphs(("CMR10", 9.963, 300))), "")
        self.assertEqual(judge.math_sizes(self.glyphs(("Times-Roman", 9.963, 300), ("QtxpctLqshvdMTMI", 7.572, 93, 9.963),
                                                       ("QtxpctLqshvdMTMI", 9.963, 83))),
                         r"\DeclareMathSizes{10.0004}{10.0004}{7.6}{5}")    # MathTime: its own (c57a p293)
        self.assertEqual(judge.math_sizes(self.glyphs(("CMR10", 10.062, 300), ("CMMI7", 6.974, 26, 10.062),
                                                       ("CMMI6", 5.978, 6, 6.974))), r"\DeclareMathSizes{10.0000}{10.0000}{7}{6}")

    def test_a_smaller_blocks_base_size_is_no_script_size(self):
        """outside arxiv.2109.04432 p5, CM maths in Times (counts and sizes as the page gives them): 23 of 37 CMMI7
        raised, vetoed by 144 Times label letters at 6.974; a \\small display's 16 CMMI9 letters, none raised, three
        CMMI6 and CMSY6 scripts raised off them. The CMMI9 had declared 9 pt scripts under 10 pt"""
        page = self.glyphs(("NimbusRomNo9L-Regu", 9.963, 300), ("CMMI10", 9.963, 40), ("CMMI7", 6.974, 23, 9.963),
                           ("CMMI7", 6.974, 14), ("NimbusRomNo9L-Regu", 6.974, 144), ("CMMI9", 8.966, 16),
                           ("CMMI6", 5.978, 3, 8.966))
        self.assertEqual(judge.math_sizes(page), "")
        # the block's own \sum a_i, its operator at the block's size: the a after it is no limit
        op = [("\u2211", 0, 0, 0, 0, 1, 1, "CMEX10", 8.966), ("a", 9.0, 0, 0, 0, 1, 1, "CMMI9", 8.966)]
        self.assertEqual(judge.math_sizes(page + op), "")
        # a size whose own letters are raised as well is a script size with its own scripts: it still votes
        raised = page + self.glyphs(("CMMI9", 8.966, 2, 9.963))
        self.assertIn("{10.0004}{10.0004}{9}", judge.math_sizes(raised))

    def test_a_big_operators_limit_is_a_script_though_a_prime_is_raised_off_it(self):
        """eqlists T1 arxiv.2210.07763 p5, acmart newtx-Libertine (positions, fonts and bp as the page gives them):
        IDF(cls) = \\frac{\\sum_{cls' \\in CLS}...}{\\sum_{cls' \\in CLS}...}, each \\sum in txexs and its limit's 6
        LibertineMathMI7 letters at 7.273 after it, none raised, the prime txsys at 5.479 raised off the s. Counted
        as a base size, 7.273 declared nothing and newtxmath's 6.6 pt set the limits: 11 glyph findings"""
        page = self.glyphs(("LinLibertineT", 9.056, 1129), ("LinLibertineT", 8.957, 900),
                           ("LibertineMathMI", 8.966, 88))

        def limit(x, y, op="txexs"):
            g = lambda t, dx, dy, font, size: (t, x + dx, y + dy, 0, 0, 1, 1, font, size)
            return [g("\u2211", 0, 0, op, 8.966), g("c", 6.92, 8.31, "LibertineMathMI7", 7.273),
                    g("l", 10.25, 8.31, "LibertineMathMI7", 7.273), g("s", 12.77, 8.31, "LibertineMathMI7", 7.273),
                    g("\u2032", 16.11, 6.21, "txsys", 5.479), g("\u2208", 18.92, 8.31, "txsys", 7.273),
                    g("C", 22.53, 8.31, "LibertineMathMI7", 7.273), g("L", 27.82, 8.31, "LibertineMathMI7", 7.273),
                    g("S", 31.89, 8.31, "LibertineMathMI7", 7.273), g("s", 37.81, 6.28, "LibertineMathMI", 8.966)]
        sums = limit(158.92, 605.11) + limit(134.76, 617.4)
        self.assertEqual(judge.math_sizes(page + sums), r"\DeclareMathSizes{9.0000}{9.0000}{7.3}{5.5}")
        # the operator makes them limits: after a letter of the text face, a prime raised off the s makes 7.273 a
        # smaller block's base size, as on arxiv.2109.04432 p5
        plain = limit(158.92, 605.11, "LibertineMathMI") + limit(134.76, 617.4, "LibertineMathMI")
        self.assertEqual(judge.math_sizes(page + plain), "")

    def test_a_small_blocks_base_letters_are_no_scripts(self):
        # arxiv.1911.08378 p3, 9 pt newtx-Libertine (bp and counts as mutool gives them): an 8 pt algorithm's base
        # letters, 182 LinLibertineI7 at 7.97 beside 96 bold keywords, its scripts 21 LinLibertineI5 at 6.18; the
        # text's scripts 33 LinLibertineI7 at 7.27 and, off those, 8 LinLibertineI5 at 5.48. Counted unraised, the
        # algorithm's letters declared 8 pt scripts and its 6.18 the scriptscripts (residual 0.0345 and 0.0189)
        ac = self.glyphs(("LinLibertineT", 8.966, 2000), ("LinLibertineI", 8.966, 228),
                         ("LinLibertineTB", 7.97, 96), ("LinLibertineI7", 7.97, 182),
                         ("LinLibertineI5", 6.18, 21, 7.97), ("LinLibertineI7", 7.273, 33, 8.966),
                         ("LinLibertineI5", 5.479, 8, 7.273))
        self.assertEqual(judge.math_sizes(ac), r"\DeclareMathSizes{9.0000}{9.0000}{7.3}{5.5}")
        # the same letters raised are scripts, and outvote the text's: the rule that cuts them is the raise
        ac = [c for c in ac if c[7:] != ("LinLibertineI7", 7.97)] + self.glyphs(("LinLibertineI7", 7.97, 182, 8.966))
        self.assertEqual(judge.math_sizes(ac), r"\DeclareMathSizes{9.0000}{9.0000}{8}{6.2}")

    def test_a_newtx_pages_scriptscripts_take_newtxmaths_own_sizes(self):
        # arxiv.2006.07859 p3, 9 pt newtx-Libertine (bp, as mutool gives them): 6 LinLibertineI7 scripts at 7.273 and
        # one scriptscript, the 2 of \iint_{M^2} at 5.479, too few to vote. Half the body (4.54) flagged it; newtxmath
        # sets 7.3 pt scripts over 5.5
        page = self.glyphs(("LinLibertineT", 9.056, 1000), ("LinLibertineI", 8.966, 55))
        self.assertEqual(judge.math_sizes(page + self.glyphs(("LinLibertineI7", 7.273, 6, 8.966))),
                         r"\DeclareMathSizes{9.0000}{9.0000}{7.3}{5.5}")
        # a script size newtxmath does not declare: its own ratio, .55 of the body
        self.assertEqual(judge.math_sizes(page + self.glyphs(("LinLibertineI7", 7.0, 6, 8.966))),
                         r"\DeclareMathSizes{9.0000}{9.0000}{7.03}{5}")
        # the same sizes in Computer Modern: LaTeX's rule, half the body
        cm = self.glyphs(("CMR9", 9.056, 1000), ("CMMI9", 8.966, 55), ("CMMI7", 7.273, 6, 8.966))
        self.assertEqual(judge.math_sizes(cm), r"\DeclareMathSizes{9.0000}{9.0000}{7.3}{4.54}")

    def test_the_size_is_named_as_a_line_is_set(self):
        # LaTeX finds a \DeclareMathSizes by the size's name: a page at 9.963 bp is set at \fontsize{10.0004}, and
        # {10} never applied there (board 113 lib:3fe71b4ef018 p328)
        ms = judge.math_sizes(self.glyphs(("CMR10", 9.963, 300), ("CMMI7", 6.974, 12, 9.963)))
        self.assertTrue(ms.startswith("\\DeclareMathSizes{%.4f}{%.4f}" % ((judge.set_size(9.963),) * 2)), ms)

    def test_every_exact_body_size_is_declared(self):
        # held-out lib:8fb4c29480b2 p4: its 12 pt body came as 11.95593 and 11.95587 bp (Type 1C rounding); the
        # declaration named only the commonest (12.0008), lines set at 12.0007 took LaTeX's 0.7 for their scripts
        # (8.37 bp against the page's CMMI8/CMR8 at 7.97: 25 glyph findings on the right characters)
        ms = judge.math_sizes(self.glyphs(("CMR12", 11.95593, 300), ("CMR12", 11.95587, 120),
                                          ("CMMI8", 7.9706, 30, 11.95593)))
        # the names a line is set at: vote_size rounds a line's glyph sizes to 4 places before set_size
        for e in (11.95593, 11.95587):
            z = "%.4f" % judge.set_size(judge.vote_size([e] * 5, False))
            self.assertIn("\\DeclareMathSizes{%s}{%s}{8}{6}" % (z, z), ms)
        self.assertNotIn("12.0008", ms, "11.95593 unrounded: a name no line is set at")

    def test_mathtime_scripts_are_the_glyphs_beside_its_maths(self):
        # board 113 lib:3fe71b4ef018 p328 (bp, as mutool gives them): MTMI rho at 9.963 and its superscript 2 in
        # Times-Roman at 6.974 one pt to its right; the running head's Times at 8.468, 250 pt above any maths
        rho = ("ρ", 0, 0, 150.0, 237.4, 155.6, 243.9, "MjhtdgMTMI", 9.963)
        two = ("2", 0, 0, 197.6, 225.4, 201.2, 230.2, "KhnwyxTimes-Roman", 6.974)
        sup = ("2", 0, 0, 156.6, 233.0, 160.2, 237.8, "KhnwyxTimes-Roman", 6.974)
        head = ("G", 0, 0, 254.5, 36.5, 260.8, 42.5, "KhnwyxTimes-Roman", 8.468)
        body = [("a", 0, 0, 60.0 + 5 * k, 300.0, 64.0 + 5 * k, 305.0, "KhnwyxTimes-Roman", 9.963) for k in range(300)]
        self.assertEqual(judge.mathtime_scripts(body + [rho, sup, two, head], 9.963), [sup])
        self.assertEqual(judge.mathtime_scripts(body + [sup, two, head], 9.963), [])            # no MathTime: none
        page = body + [rho] * 6 + [sup] * 6 + [head] * 9          # more running head than scripts: the scripts win
        self.assertEqual(judge.math_sizes(page), r"\DeclareMathSizes{10.0004}{10.0004}{7}{5}")
        self.assertEqual(judge.math_sizes(body + [rho] * 6 + [sup] * 4 + [head] * 9), "")      # too few to tell

    def test_formula_line_takes_its_base_size(self):
        cs = [8.966] * 11 + [7.273] * 12
        self.assertEqual((judge.vote_size(cs, True), judge.vote_size(cs, False)), (8.966, 7.273))
        self.assertEqual(judge.vote_size([9.963] * 30 + [4.981] * 2, True), 9.963)    # scripts at 0.5: the base
        self.assertEqual(judge.vote_size([9.963] * 30, True), 9.963)                  # no scripts: the commonest
        self.assertEqual(judge.vote_size([6.974] * 23 + [9.963] * 5, True), 9.963)     # a \tfrac numerator
        self.assertEqual(judge.vote_size([6.974] * 23 + [9.963] * 1, True), 6.974)     # one glyph is no base
        self.assertEqual(judge.vote_size([], True), 10.0)
        # line_size: the smaller glyphs are scripts only where one stands off the baseline (lib:a66626da9d06 p197)
        at = lambda n, z, y: [("x", 0, y, 0, 0, 0, 0, "Times-Roman", z)] * n
        size = lambda cs: judge.line_size(cs, [True] * len(cs), True, 10.0)
        self.assertEqual(size(at(24, 14.99, 775.9) + at(16, 20.24, 774.4)), 14.99, "words of two sizes")
        self.assertEqual(size(at(24, 14.99, 778.0) + at(16, 20.24, 774.4)), 20.24, "subscripts")
        self.assertEqual(size(at(23, 14.99, 775.9) + at(1, 14.99, 767.0) + at(16, 20.24, 774.4)), 20.24, "one script")
        self.assertEqual(size(at(24, 7.0, 93.0) + at(3, 10.0, 100.0) + at(3, 10.0, 120.0)), 10.0, "two rows")
        self.assertEqual(judge.vote_size([8.903] * 26 + [8.966] * 11 + [5.978] * 2, True), 8.903)  # two families

    def test_scripts_of_a_nameless_type3_base_are_not_the_size(self):
        """arxiv.2002.06055 p124: bbm's C^{a_{ij}}, the C in a Type 3 font that states no size (its own glyphs)"""
        T3, PA = "Type3 (469 0 R)", "URWPalladioL-Ital"
        C = ("C", 272.71, 441.1, 272.71, 434.04, 280.87, 441.36, T3, 0.12)
        a = ("a", 281.11, 436.67, 281.11, 433.02, 284.47, 436.75, PA, 7.57)
        i = ("i", 284.71, 438.35, 284.71, 434.09, 286.37, 438.4, PA, 5.98)
        j = ("j", 286.87, 438.35, 286.87, 434.09, 288.53, 440.0, PA, 5.98)
        size = lambda cs, formula=True: judge.line_size(cs, [c[7] != T3 for c in cs], formula, 9.963)
        self.assertEqual(size([C, a, i, j]), 9.963)
        self.assertEqual(size([C, a, i, j], False), 5.98)                # a text line: the commonest
        low = a[:2] + (443.0,) + a[3:]                                  # a subscript
        self.assertEqual(size([C, low]), 9.963)
        x = ("x", 300.0, 441.1, 300.0, 436.0, 304.0, 441.2, PA, 7.57)
        self.assertEqual(size([C, a, x]), 7.57)                         # a small formula: its x is on the baseline
        under = a[:1] + (274.0, 448.0, 274.0, 444.4, 277.4, 448.1) + a[7:]
        self.assertEqual(size([C, under]), 7.57)                        # a small fraction, C over a: no script
        far = a[:1] + (290.0, 436.67, 290.0, 433.02, 293.4, 436.75) + a[7:]
        self.assertEqual(size([C, far]), 7.57)                          # not next to the C
        big = a[:8] + (9.963,)
        self.assertEqual(size([C, big]), 9.963)
        named = C[:7] + (PA, 7.57)                                      # no nameless glyph: the vote
        self.assertEqual(size([named, a]), 7.57)

    def test_a_lone_maths_base_holds_its_size(self):
        """held-out lib:2023a78eb00d p262: \\(B_{\\{1,3\\}}\\), one CMMI10 base over five 7 pt script glyphs"""
        cs = [9.963] + [6.974] * 5
        self.assertEqual(judge.vote_size(cs, True, 10.0, (9.963,)), 9.963)       # the base is CMMI: it holds
        self.assertEqual(judge.vote_size(cs, True), 6.974)                       # one glyph of another font: no base
        self.assertEqual(judge.vote_size(cs, False, 10.0, (9.963,)), 6.974)      # a text line: the commonest
        self.assertEqual(judge.vote_size([9.963] * 6, True, 10.0, (9.963,)), 9.963)     # no scripts: as before
        self.assertEqual(judge.vote_size([6.974] * 6 + [9.963], True, 10.0, (6.974,)), 6.974)   # base not CMMI
        for name, hit in (("CMMI10", True), ("ABCDEF+CMSY10", True), ("CMMIB10", False), ("CMR10", False),
                          ("XCMMI10", False), ("CMSY7", True)):
            self.assertEqual(bool(re.search(judge.MATHBASE, name)), hit, name)


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class JudgePageMathSizes(unittest.TestCase):
    """a page whose maths sizes are not its package's (2018's newtxmath set 9 pt scripts at 7.3 pt, today's at 6.6:
    board 1805.01788 p3): the scripts are set at the page's sizes, so a correct reading's scripts pair cleanly"""

    def test_scripts_at_the_page_size(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-msz-") as d:
            line = "Here $a_{i} + b_{j}^{k} = c_{m} + d_{n} + e_{p} + f_{q}$ holds for all of them."
            _accent_case(d, "s", line, "Here \\(a_{i} + b_{j}^{k} = c_{m} + d_{n} + e_{p} + f_{q}\\) holds for all of them.",
                         "\\DeclareMathSizes{10}{10}{8}{6}\n")
            pdf = os.path.join(d, "s", "page.pdf")
            self.assertIn("CMMI8", subprocess.run(["pdffonts", pdf], capture_output=True, text=True).stdout)
            out = io.StringIO()
            res = judge.judge(pdf, 1, os.path.join(d, "s", "r.lines.json"), os.path.join(d, "s", "g"), out=out,
                              route="glyph", setter=False)
            flagged = [ln for ln in out.getvalue().splitlines() if ln.startswith("G ") and ln.split()[8] == "1"]
            self.assertEqual((res["glyph"], res["style"]), (0, 0), flagged)


    def test_scripts_at_the_page_size_on_a_size_that_does_not_snap(self):
        # board 1805.01788 p3's body, 9 pt, is reported as 8.966 bp (8.9996 pt) and set at 9 (within SNAP_MIN and
        # below 9: never below the size it rounds to). Its declaration must be named as the line's size is written,
        # {9} is another size to LaTeX than {9.0000}, and the scripts fell back to 0.7 of the body (6.3 pt, CMMI6)
        # against the page's 7.3 (CMMI7). Board 113 lib:3fe71b4ef018 p328 is the same at 10.0004, kept above 10
        with tempfile.TemporaryDirectory(prefix="test-judge-msz-") as d:
            line = "Here $a_{i} + b_{j}^{k} = c_{m} + d_{n} + e_{p} + f_{q}$ holds for all of them."
            _accent_case(d, "s", "\\fontsize{9}{10.8}\\selectfont " + line,
                         "Here \\(a_{i} + b_{j}^{k} = c_{m} + d_{n} + e_{p} + f_{q}\\) holds for all of them.",
                         "\\usepackage{fix-cm}\\DeclareMathSizes{9}{9}{7.3}{5.5}\n")
            pdf = os.path.join(d, "s", "page.pdf")
            self.assertIn(8.966, {round(c[8], 3) for c in judge.chars(pdf, 1, 1)[0]})          # 1805 p3's body
            self.assertIn("CMMI7", subprocess.run(["pdffonts", pdf], capture_output=True, text=True).stdout)
            out = io.StringIO()
            res = judge.judge(pdf, 1, os.path.join(d, "s", "r.lines.json"), os.path.join(d, "s", "g"), out=out,
                              route="glyph", setter=False)
            flagged = [ln for ln in out.getvalue().splitlines() if ln.startswith("G ") and ln.split()[8] == "1"]
            self.assertEqual((res["glyph"], res["style"]), (0, 0), flagged)


    def test_an_8pt_line_is_set_in_the_8pt_designs(self):
        # heldout2 lib:9b9d0d0e9249 p22: 8 pt is reported as 7.97 bp, 7.9999 pt; set so, fix-cm took SFRM0700 and
        # CMMI7, and the page's CMR8 letters flagged (266 of 1364 against CMR10's 0 of 988)
        with tempfile.TemporaryDirectory(prefix="test-judge-msz-") as d:
            # the page's PDF states 7.97 bp (pdflatex's own 8 pt is 7.9701, 8.0000 pt, and never showed it): CMR8 at
            # 7.9999 pt is that size in the 8 pt design, as the page has it
            line = "{\\font\\eightrm=cmr8 at 7.9999pt \\eightrm Within the table the rows hold for every one of them.}"
            _accent_case(d, "s", line, "Within the table the rows hold for every one of them.")
            pdf = os.path.join(d, "s", "page.pdf")
            self.assertIn(7.97, {round(c[8], 2) for c in judge.chars(pdf, 1, 1)[0]})
            out = io.StringIO()
            res = judge.judge(pdf, 1, os.path.join(d, "s", "r.lines.json"), os.path.join(d, "s", "g"), out=out,
                              route="glyph", setter=False)
            flagged = [ln for ln in out.getvalue().splitlines() if ln.startswith("G ") and ln.split()[8] == "1"]
            self.assertGreater(res["glyphs"], 40)
            self.assertEqual((res["glyph"], res["style"]), (0, 0), flagged)

    def test_a_label_with_one_base_is_set_at_the_base_size(self):
        # held-out lib:2023a78eb00d p262's labels: one 10 pt base, more script glyphs at 7; voted 7, the line was set
        # at 7 and its scripts at 5
        with tempfile.TemporaryDirectory(prefix="test-judge-msz-") as d:
            res, out = _accent_case(d, "s", "$B_{\\{1,3\\}}$", "\\( B_{\\{1,3\\}} \\)", typ="math")
            flagged = [ln for ln in out if ln.startswith("G ") and ln.split()[8] == "1"]
            self.assertEqual((res["glyph"], res["style"]), (0, 0), flagged)


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class JudgeFractionBarOnTheAxis(unittest.TestCase):
    """a display line's text-style fractions read as display-style \\frac (board34 lib:6d90e8d27b8b p174 L14): the
    numerals are glyph findings, the bars lie on the same maths axis and match; a bar placed by its own numeral's
    offset was a missing and an invented rule per fraction"""

    def test_a_bar_is_measured_against_its_own_fraction(self):
        """bar_shift: both of its own rows must say the same; px at 400 dpi"""
        k = 72 / 400
        def pairs(up, down, page="ABCDEF+CMMI10"):     # a numerator's and a denominator's glyph, set that many px lower
            g = lambda y, f="CMMI10": ("x", 0.0, y * k, 110 * k, (y - 20) * k, 130 * k, y * k, f)
            return [(g(80 + up, page), g(80)), (g(140 + down, page), g(140))]
        box = (100, 99, 160, 101)               # rendered, its middle at 100
        self.assertAlmostEqual(judge.bar_shift(100, box, pairs(0, 0)), 0)
        self.assertAlmostEqual(judge.bar_shift(97, box, pairs(0, 0)), 3, msg="the page's bar is 3 px higher")
        self.assertAlmostEqual(judge.bar_shift(103, box, pairs(0, 0)), -3)
        self.assertAlmostEqual(judge.bar_shift(97, box, pairs(0, 0, "DknvqhCMMI10")), 3, msg="a prefix without its +")
        self.assertAlmostEqual(judge.bar_shift(103, box, pairs(3, 3)), 0, msg="the whole fraction is 3 px lower")
        self.assertAlmostEqual(judge.bar_shift(100, box, pairs(-5, 0)), 0, msg="only the numerator is set elsewhere")
        self.assertAlmostEqual(judge.bar_shift(97, box, pairs(0, 0)[:1]), 0, msg="nothing under it: no fraction")
        self.assertIsNone(judge.bar_shift(97, box, pairs(0, 0, "ABCDEF+MTMI")), "another maths font: not checked")
        self.assertIsNone(judge.bar_shift(97, box, pairs(0, 0)[:1] + pairs(0, 0, "ABCDEF+MTMI")[1:]), "one row of two")
        self.assertIsNone(judge.bar_shift(97, box, pairs(0, 0), ours=False), "a face TeX lacks on the line")
        self.assertEqual(judge.bar_shift(97, box, pairs(0, 0)[:1], ours=False), 0, "no fraction: nothing unchecked")
        # T1 arxiv.0903.2087 p12, 400 dpi: \underline under a subscript c (its foot 12 px over the rule, 20 px tall), the
        # gather*'s next line 146 px under it. An underline 3 px lower than printed is no fraction bar 3 px off
        g = lambda y, h: ("c", 0.0, y * k, 110 * k, (y - h) * k, 130 * k, y * k, "CMMI10")
        under = [(g(88, 20), g(88, 20)), (g(266, 20), g(266, 20))]
        self.assertAlmostEqual(judge.bar_shift(97, box, under), 0, msg="an underline over the next line")
        tall = [under[0], (g(310, 79), g(310, 79))]     # the next line's \big), 79 px tall, its top 131 px under the rule
        self.assertAlmostEqual(judge.bar_shift(97, box, tall), 0, msg="a tall glyph on the far side")
        self.assertAlmostEqual(judge.bar_shift(97, box, [under[0], (g(140, 20), g(140, 20))]), 3, msg="at its rows: a bar")

    def test_a_bar_three_pixels_off_its_fraction_is_a_finding(self):
        """0.54 pt, 3 px: half of the bar still lies within tol of the reading's, so it passed (known limit of 6867713)"""
        read = r"\(\displaystyle x=\frac{a+b}{c+d}+y\)"
        for up, down, n in ((0, 0, 0), (0.54, 0.54, 2), (-0.54, -0.54, 2), (0.54, 0, 0)):
            lift = lambda v, body: r"\raisebox{%spt}{$\displaystyle %s$}" % (v, body)
            page = r"$\displaystyle x=\frac{%s}{%s}+y$" % (lift(up, "a+b"), lift(down, "c+d"))
            with self.subTest(up=up, down=down), tempfile.TemporaryDirectory(prefix="test-judge-height-") as d:
                res, out = _accent_case(d, "x", page, read, "\\usepackage{amsmath}\n", "glyph", setter=False)
                self.assertEqual(sorted(l.split()[2] for l in out if l.startswith("R ")), ["invented", "missing"][:n])
                self.assertEqual((res["rules_a"], res["rules_missing"]), (1, n // 2))
                self.assertNotIn("lines_bar_unchecked", res)

    def test_a_line_whose_bar_height_is_not_checked_is_counted(self):
        """a face TeX lacks on the line (CMMI made one here): the bar 3 px off passes, and the count says so"""
        read, lift = r"\(\displaystyle x=\frac{a+b}{c+d}+y\)", r"\raisebox{-0.54pt}{$\displaystyle %s$}"
        page = r"$\displaystyle x=\frac{%s}{%s}+y$" % (lift % "a+b", lift % "c+d")
        with tempfile.TemporaryDirectory(prefix="test-judge-height-") as d:
            with mock.patch.object(judge, "unsettable", lambda f: "CMMI" in f):
                res, out = _accent_case(d, "x", page, read, "\\usepackage{amsmath}\n", "glyph", setter=False)
        self.assertEqual([l for l in out if l.startswith("R ")], [])
        self.assertEqual(res["lines_bar_unchecked"], 1)

    def test_two_nested_bars_of_one_width_are_no_frame_to_each_other(self):
        """held-out lib:7e9f02b4f39f p287: (1 - b/c) / (1 + b/c), the inner bars of one width. Each was the other's frame, no
        glyph was left in it, and the bars took the offset of the brackets elsewhere on the line"""
        with tempfile.TemporaryDirectory(prefix="test-judge-nested-") as d:
            tail = r"=\frac{1-\dfrac{a+b+c}{2bc}}{1+\dfrac{a+b+c}{2bc}}"
            page = r"$\displaystyle \tan^{2}\raisebox{2pt}{$\displaystyle\Bigl(\frac{x}{2}\Bigr)$}" + tail + "$"
            read = r"\(\displaystyle \tan^{2}\Bigl(\frac{x}{2}\Bigr)" + tail + r"\)"
            res, out = _accent_case(d, "x", page, read, "\\usepackage{amsmath}\n", "glyph", setter=False)
            mid = lambda l: (float(l.split()[3]) + float(l.split()[5])) / 2
            rules = [l for l in out if l.startswith("R ")]
            right = max(float(l.split()[14]) for l in out if l.startswith("G "))
            self.assertEqual([l for l in rules if mid(l) > 0.6 * right], [], "the nested fraction is the page's")
            self.assertEqual(res["rules_a"], 4)

    def test_style_of_a_fraction_moves_glyphs_not_its_bar(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-axis-") as d:
            tail = ", \\mathrm{also} \\ln |x| = c + \\ln |t + 1| - t + \\ln |t + 1|"     # p174's baseline, as there
            page = "$\\displaystyle \\int \\tfrac{dx}{x} = \\int \\tfrac{t^2}{t+1}\\, dt = \\tfrac{1}{2} t^2 + c" + tail + "$"
            read = "\\[ \\int \\frac{dx}{x} = \\int \\frac{t^2}{t+1}\\, dt = \\frac{1}{2} t^2 + c" + tail + " \\]"
            _accent_case(d, "f", page, read, "\\usepackage{amsmath}\n", typ="math")
            buf = io.StringIO()
            res = judge.judge(os.path.join(d, "f", "page.pdf"), 1, os.path.join(d, "f", "r.lines.json"),
                              os.path.join(d, "f", "g"), out=buf, route="glyph", setter=False)
            out = buf.getvalue().splitlines()
            self.assertEqual(res["rules_a"], 3, out[-12:])                    # the fixture holds three bars
            self.assertGreater(res["glyph"], 0, out[-12:])                    # and the wrong style is found
            self.assertEqual((res["rules_missing"], res["rules_invented"]), (0, 0), [ln for ln in out if ln[:2] == "R "])


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class JudgeEsintIntegrals(unittest.TestCase):
    """esint's integrals are named acute and circumflex and have no ToUnicode map (board lib:6d90e8d27b8b p174): the
    outline decides, so both sides read them as integrals and a correct \\int reading pairs them as glyphs"""

    def test_esint_integral_reads_as_integral(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-esint-") as d:
            line = "Es gilt $\\int x\\,dx = \\int t\\,dt$ hier und dort."
            _accent_case(d, "e", line, "Es gilt \\(\\int x\\,dx = \\int t\\,dt\\) hier und dort.", "\\usepackage{esint}\n")
            pdf = os.path.join(d, "e", "page.pdf")
            self.assertIn('glyph="acute"', judge.trace_text(pdf, 1, 1))     # the fixture holds the named integral
            self.assertIn(r"\usepackage{esint}", judge.font_preamble(pdf, 1)[1])
            out = io.StringIO()
            res = judge.judge(pdf, 1, os.path.join(d, "e", "r.lines.json"), os.path.join(d, "e", "g"), out=out,
                              route="glyph", setter=False)
            text = out.getvalue()
            ints = [ln for ln in text.splitlines() if ln.startswith("G L0 &#x222b; &#x222b; 1 ")]
            self.assertEqual(len(ints), 2, text[-1500:])
            self.assertEqual((res["unpaired_A"], res["unpaired_B"], res["glyph"]), (0, 0, 0), text[-1500:])
            self.assertNotIn("&#xb4;", text)


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class JudgeBiolinumLine(unittest.TestCase):
    """a Biolinum line on a Libertine page (acmart's title, board 1805.01788 p3) is set in Biolinum, not in the
    page's Libertine serif"""

    def test_biolinum_line_is_set_in_biolinum(self):
        self.assertEqual(judge.line_family(["ABCDEF+LinBiolinumT"] * 3, "libertine"), "LinuxBiolinumT-TLF")
        self.assertIsNone(judge.line_family(["ABCDEF+LinLibertineT"], "libertine"))
        with tempfile.TemporaryDirectory(prefix="test-judge-bio-") as d:
            line = "{\\biolinum Equity of Attention: Amortizing Fairness} $x$"
            _accent_case(d, "bio", line, "Equity of Attention: Amortizing Fairness \\(x\\)", "\\usepackage{libertine}\n")
            out = io.StringIO()
            res = judge.judge(os.path.join(d, "bio", "page.pdf"), 1, os.path.join(d, "bio", "r.lines.json"),
                              os.path.join(d, "bio", "g"), out=out, route="glyph", setter=False)
            fonts = subprocess.run(["pdffonts", os.path.join(d, "bio", "g", "lines.pdf")], capture_output=True,
                                   text=True).stdout
            self.assertIn("LinBiolinumT", fonts)
            self.assertEqual((res["glyph"], res["style"]), (0, 0), [ln for ln in out.getvalue().splitlines()
                                                                    if ln.startswith("G ") and ln.split()[8] == "1"])


@unittest.skipUnless(all(map(shutil.which, ("pdflatex", "mutool"))), "needs pdflatex and mutool")
class JudgeMarksHome(unittest.TestCase):
    """a \\vec arrow that opens a line: mutool's stext hangs it, with no width, on the end of the line before
    (held-out 1411.5002 p52, 7 of 42 arrows a side unpaired); marks_home puts it where the page draws it"""

    def test_a_drawn_mark_is_no_ligature_letter(self):
        """arxiv.2211.06384 p3: i \\neq \\ell, the \\not at the end of the i; an fi's i there moves into its glyph"""
        i = ("i", 56.843, 25.931, 56.843, 21.0, 59.6618, 26.0, "CMMI7", 6.974)
        bar = ("&#x338;", 59.6618, 25.931, 59.6618, 21.0, 59.6618, 27.4, "CMSY7", 6.974)
        m = (6.974, 0.0, 0.0, -6.974)
        ti, tbar = ("i", "i", 56.843, 25.931, "CMMI7", m), ("̸", "negationslash", 59.6618, 25.931, "CMSY7", m)
        self.assertEqual(judge.spelled([i, bar], [ti, tbar]), [i, bar])
        self.assertLess(judge.spelled([i, bar], [ti])[1][1], 59.0)       # drawn by no glyph of its own: as before
        f = ("f",) + i[1:]
        second = ("i", 59.6618, 25.931, 59.6618, 21.0, 59.6618, 26.0, "CMR7", 6.974)
        self.assertLess(judge.spelled([f, second], [("f", "fi", 56.843, 25.931, "CMR7", m),
                                                    ("i", "", 59.6618, 25.931, "CMR7", m)])[1][1], 59.0)

    def page(self, d, before="fields of the frame $\\vec{B}$ here, (5.4)\\par\\vskip20pt "):
        with open(os.path.join(d, "v.tex"), "w") as fh:
            fh.write("\\documentclass{article}\\pagestyle{empty}\\parindent0pt\\begin{document}\\hsize200pt\n"
                     + before + "$\\vec{E}+c=\\vec{F}$\\end{document}\n")
        subprocess.run(["pdflatex", "-interaction=batchmode", "v.tex"], cwd=d, capture_output=True, check=True)
        pdf = os.path.join(d, "v.pdf")
        text = judge.trace_text(pdf, 1, 1)
        return judge.chars(pdf, 1, 1)[0], judge.trace(pdf, 1, 1, text)[1], setter.advances(text)

    def test_an_arrow_opening_a_line(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-marks-", dir=os.environ.get("TMPDIR")) as d:
            cs, traced, adv = self.page(d)
        at = lambda out, ch: next(c for c in out if c[0] == ch)
        arrows = [i for i, c in enumerate(cs) if c[0] == "&#x20d7;"]
        self.assertEqual(len(arrows), 3)
        e = at(cs, "E")
        self.assertLess(cs[arrows[1]][2], e[2] - 15, "stext no longer misplaces it: the fixture shows nothing")
        home = judge.marks_home(cs, traced, adv)
        self.assertEqual([c for i, c in enumerate(home) if i not in arrows],
                         [c for i, c in enumerate(cs) if i not in arrows])
        for i, ch in zip(arrows, "BEF"):
            c, base = home[i], at(home, ch)
            self.assertLess(abs(c[2] - base[2]), 4, ch)                    # over its own letter, in its line
            self.assertTrue(base[3] - 1 < (c[3] + c[5]) / 2 < base[5] + 1, (ch, c, base))
            self.assertAlmostEqual(c[5] - c[3], 0.5 * 9.963, delta=0.05)   # cmmi10's arrow: 0.5 em
            self.assertEqual(c[7:], cs[i][7:])
            self.assertAlmostEqual(c[6] - c[2], cs[i][6] - cs[i][2], places=3)   # the quad goes with its origin
        # a mark that is the page's first glyph keeps its width in stext: it counts too (a snippet's display)
        with tempfile.TemporaryDirectory(prefix="test-judge-marks-", dir=os.environ.get("TMPDIR")) as d:
            first, tr1, adv1 = self.page(d, "")
        self.assertEqual(first[0][0], "&#x20d7;")
        self.assertGreater(first[0][5] - first[0][3], 1)
        f, letter = [c for c in judge.marks_home(first, tr1, adv1) if c[0] == "&#x20d7;"][1], at(first, "F")
        self.assertTrue(letter[3] < (f[3] + f[5]) / 2 < letter[5] + 1, (f, letter))
        self.assertGreater(f[5] - f[3], 1)
        # no advance: the mark's ink is not at its origin, and it stays; but TeX's \\not draws from its origin
        none = {k: 0.0 for k in adv}
        self.assertEqual(judge.marks_home(cs, traced, none), cs)
        slash = lambda ch, x: [(ch,) + tuple(c[1:]) if c[0] == x else c for c in (cs if ch[0] == "&" else traced)]
        got = judge.marks_home(slash("&#x338;", "&#x20d7;"), slash("\u0338", "\u20d7"), none)
        self.assertEqual([c[1:3] for c in got], [c[1:3] for c in home])
        # marks the two lists do not count the same stay where stext has them
        self.assertEqual(judge.marks_home(cs, [g for g in traced if g[0] != "\u20d7"] + [g for g in traced if g[0] == "\u20d7"][1:],
                                          adv), cs)


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class JudgeNewtxLibertine(unittest.TestCase):
    """a page set with newtxmath[libertine] (maths letters in LinLibertineI, board 1805.01788 p3) is judged with that
    option: plain newtxmath sets the letters in NewTXMI and flags them"""

    def test_libertine_maths_letters(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-ntxl-") as d:
            line = "Let $x_i + y \\leq a b$ hold for every $n$ here."
            _accent_case(d, "m", line, "Let \\(x_i + y \\leq a b\\) hold for every \\(n\\) here.",
                         "\\usepackage{libertine}\\usepackage[libertine]{newtxmath}\n")
            pdf = os.path.join(d, "m", "page.pdf")
            fam, pre = judge.font_preamble(pdf, 1)
            self.assertEqual((fam, pre.count("newtxmath")), ("libertine", 1), pre)
            self.assertIn(judge.NEWTX_LIBERTINE, pre)
            out = io.StringIO()
            res = judge.judge(pdf, 1, os.path.join(d, "m", "r.lines.json"), os.path.join(d, "m", "g"), out=out,
                              route="glyph", setter=False)
            self.assertEqual((res["glyph"], res["style"]), (0, 0), [ln for ln in out.getvalue().splitlines()
                                                                    if ln.startswith("G ") and ln.split()[8] == "1"])

    @unittest.skipUnless(os.path.exists(judge.INKCMP), "needs build/inkcmp")
    def test_an_older_newtx_pages_ell_and_calligraphic_scripts(self):
        """arxiv.2006.07859 (acmart): \\ell from rtxmi, \\mathcal from cmsy at omscmsy.fd's own sizes (CMSY7 at 7 pt
        in 7.3 pt scripts). Set as today's newtxmath and fix-cm do, the right \\ell and \\mathcal{A} are flagged"""
        page = ("\\usepackage{libertine}\\usepackage[libertine]{newtxmath}\n"
                "\\DeclareFontFamily{OML}{oldnx}{\\skewchar\\font127 }\\DeclareFontShape{OML}{oldnx}{m}{it}"
                "{<-6.3>rtxmi5<6.3-8.6>rtxmi7<8.6->rtxmi}{}\\DeclareSymbolFont{oldnx}{OML}{oldnx}{m}{it}"
                "\\DeclareMathSymbol{\\ell}{\\mathord}{oldnx}{96}\\DeclareMathAlphabet{\\mathcal}{OMS}{cmsy}{m}{n}\n"
                "\\DeclareMathSizes{9}{9}{7.3}{5.5}\n")
        line = "Let $\\ell_{I} + x_{\\mathcal{A}} \\leq \\ell_{J} y_{\\mathcal{A}} + \\mathcal{A} a_{\\ell} + b_{kmn} + c_{xyz}$ hold here."   # letters enough to vote 7.3 pt
        keep = {n: getattr(judge, n) for n in ("LEGACY_ITALIC", "ELL_RTXMI", "CMSY_FIXED")}

        def run(**off):
            judge.LEGACY_ITALIC = re.compile(r"^(?:LinLibertineI|LibertineMathMI)\d*$")   # TeX ships only today's italic
            for n, v in off.items():
                setattr(judge, n, v)
            try:
                with tempfile.TemporaryDirectory(prefix="test-judge-ell-", dir=os.environ.get("TMPDIR")) as d:
                    out = io.StringIO()
                    _accent_case(d, "l", "{\\fontsize{9}{11}\\selectfont " + line + "}", line, page)
                    pdf = os.path.join(d, "l", "page.pdf")
                    res = judge.judge(pdf, 1, os.path.join(d, "l", "r.lines.json"), os.path.join(d, "l", "g"), out=out,
                                      route="glyph", setter=False,
                                      extra_pre="\\DeclareMathAlphabet{\\mathcal}{OMS}{cmsy}{m}{n}")   # eqlists' cell
                    bad = {g[2] for g in map(str.split, out.getvalue().splitlines()) if g[0] == "G" and g[5] != "0"}
                    self.assertGreaterEqual(sum(ln.startswith("G ") for ln in out.getvalue().splitlines()), 16)
                    return res["glyph"] + res["unpaired_A"] + res["unpaired_B"], bad, judge.font_preamble(pdf, 1)[1]
            finally:
                for n, v in keep.items():
                    setattr(judge, n, v)
        n, bad, pre = run()
        self.assertEqual((n, bad), (0, set()))
        self.assertIn(judge.ELL_RTXMI, pre)
        self.assertIn(judge.CMSY_FIXED, pre)
        self.assertEqual(run(ELL_RTXMI="")[1], {"&#x2113;"})
        self.assertEqual(run(CMSY_FIXED="")[1], {"A"})

    def test_a_symbol_font_is_no_text_face(self):
        """a one-line page whose + (txsys) outnumber its words' letters: txsys was taken for the page's own text face,
        and "Let" and "and" were set in it and lost, 6 glyphs unpaired on a right reading"""
        line = "Let $x_{a_{j}} + y_{b_{j}} + z_{c_{n}} + a_{j} + x_{n_{j}}$ and $x_{i_{j}} + a_{i} + b_{k} + c_{n} + y_{m_{j}}$"
        with tempfile.TemporaryDirectory(prefix="test-judge-txsys-", dir=os.environ.get("TMPDIR")) as d:
            res, _ = _accent_case(d, "t", "{\\fontsize{9}{11}\\selectfont " + line + "}", line,
                                  "\\usepackage{libertine}\\usepackage[libertine]{newtxmath}\n"
                                  "\\DeclareMathSizes{9}{9}{7.3}{5.5}\n", route="glyph")
        self.assertEqual((res["glyph"], res["style"], res["unpaired_A"], res["unpaired_B"]), (0, 0, 0, 0))

    def test_cmsy_at_its_design_sizes(self):
        real = judge.stext
        fonts = lambda *fs: "".join('<font name="%s" size="%s">' % f for f in fs)
        try:
            for xml, want in ((fonts(("ABCDEF+CMSY7", "6.9738"), ("ABCDEF+CMSY9", "8.9664")), True),
                              (fonts(("ABCDEF+CMSY7", "7.2727"), ("ABCDEF+CMSY9", "8.9664")), False),
                              (fonts(("ABCDEF+CMMI7", "6.9738")), False)):
                judge.stext = lambda *a, xml=xml: xml
                self.assertIs(judge.cmsy_at_design("x.pdf", 1), want, xml)
        finally:
            judge.stext = real

    def test_plain_newtx_page_keeps_plain_newtxmath(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-ntx-") as d:
            _accent_case(d, "t", "Let $x_i + y$ hold.", "Let \\(x_i + y\\) hold.",
                         "\\usepackage{newtxtext}\\usepackage{newtxmath}\n")
            pre = judge.font_preamble(os.path.join(d, "t", "page.pdf"), 1)[1]
            self.assertIn("\\usepackage{newtxmath}", pre)
            self.assertNotIn(judge.NEWTX_LIBERTINE, pre)


class JudgeMathsLetterFace(unittest.TestCase):
    """S2: a maths letter in the wrong face is a glyph finding, counted also as maths_style; a text letter in the wrong
    face stays a style finding. A pair is a maths letter when the page sets it in a maths-letter font, or the reading
    sets it in maths: the snippet colours its maths MATHS_COLOUR, the only mark that separates a maths x from a
    \\textit x under mathptmx (the nine held-out pages whose \\mathrm x read better than the plain x)."""

    def test_the_mark_is_on_maths_glyphs_only(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-mark-") as d:
            with open(os.path.join(d, "m.tex"), "w") as fh:
                fh.write("\\documentclass[multi=pline,border=2pt,varwidth=60cm]{standalone}" + judge.MATHMARK +
                         "\\usepackage{amsmath}\\usepackage{mathptmx}\\begin{document}\\begin{pline}" + judge.INKOFF +
                         "Tq \\textit{v} and $x+\\mathrm{y}^{z}$ and \\[ \\frac{a}{b} \\] end.\\end{pline}"
                         "\\begin{pline}" + judge.INKOFF + "Next $w$ line.\\end{pline}"
                         "\\begin{pline}" + judge.INKOFF + "Bold $\\boldsymbol{g}_{k}+q$ s.\\end{pline}\\end{document}\n")
            subprocess.run(["pdflatex", "-interaction=nonstopmode", "m.tex"], cwd=d, capture_output=True, check=True)
            pdf = os.path.join(d, "m.pdf")
            pages = judge.chars(pdf, 1, 3, marked=True)
            got = [(c[0], getattr(c[7], "maths", False)) for c in pages[0]]
            self.assertEqual([c for c, m in got if m], ["x", "+", "y", "z", "a", "b"], got)
            self.assertEqual([c for c, m in got if not m], ["T", "q", "v", "a", "n", "d", "a", "n", "d", "e", "n", "d",
                                                          "."], "text, \\textit included, and text after maths")
            self.assertEqual([c[0] for c in pages[1] if getattr(c[7], "maths", False)], ["w"], "a line starts black")
            nested = [(c[0], getattr(c[7], "maths", False)) for c in pages[2]]   # \\boldsymbol's own inner $..$
            self.assertEqual([c for c, m in nested if m][-3:], ["k", "+", "q"], nested)
            self.assertEqual([c for c, m in nested if not m][-2:], ["s", "."], nested)
            self.assertFalse(any(getattr(c[7], "maths", False) for c in judge.chars(pdf, 1, 2)[0]),
                             "the page's side is never read for the mark")
            self.assertEqual(judge.MathsFont("CMMI10"), "CMMI10")

    def test_which_pairs_are_maths_face_errors(self):
        m, mi = judge.MathsFont("NimbusRomNo9L-Regu"), judge.MathsFont("NimbusRomNo9L-ReguItal")
        self.assertTrue(judge.maths_face("x", "xi", "-", "ABCDEF+CMMI10", "CMR10"), "\\mathrm x, unmarked: the page's font")
        self.assertTrue(judge.maths_face("x", "xi", "i", "CMMI10", "CMTI10"), "\\textit{x} for a maths x")
        self.assertTrue(judge.maths_face("&#x3b1;", "xi", "-", "CMMI10", "CMR10"), "Greek, in mutool's spelling")
        self.assertTrue(judge.maths_face("x", "xi", "-", "LMMathItalic10-Regular", "CMR10"))
        self.assertTrue(judge.maths_face("x", "i", "-", "NimbusRomNo9L-ReguItal", m), "the reading set it in maths")
        self.assertFalse(judge.maths_face("x", "i", "-", "NimbusRomNo9L-ReguItal", "NimbusRomNo9L-Regu"), "text")
        self.assertFalse(judge.maths_face("1", "x", "-", "CMMI10", m), "a digit is no letter")
        self.assertFalse(judge.maths_face("(", "-", "x", "CMR10", m))
        self.assertFalse(judge.maths_face("x", "xi", "i", "MjhtdgMTMI", mi), "MathTime against mathptmx: the stand-in")
        self.assertFalse(judge.maths_face("y", "i", "xi", "NimbusRomNo9L-ReguItal", judge.MathsFont("CMMI10")))
        self.assertTrue(judge.maths_face("x", "xi", "x", "CMMI10", judge.MathsFont("CMSY10")), "upright in maths")
        self.assertFalse(judge.maths_face("p", "xbi", "i", "HcxldrTdxpbjMTMIB", mi), "MathTime: no font draws its bold")
        self.assertFalse(judge.maths_face("x", "xi", "-", "MjhtdgMTMI", "NimbusRomNo9L-Regu"), "nor any MathTime face")

    def test_count_makes_a_maths_letter_face_a_glyph_finding(self):
        for maths, kind, keys in ((True, "g", ("glyph", "maths_style")), (False, "s", ("style",))):
            res = collections.Counter()
            self.assertEqual(judge.count(res, "x", "x", "xi", "-", "CMMI10", True, 0.0, maths=maths), kind)
            self.assertEqual(sorted(k for k in ("glyph", "maths_style", "style") if res[k]), sorted(keys))
            self.assertEqual(res["flagged"], 1)
        res = collections.Counter()      # another letter stays a glyph finding, never maths_style
        self.assertEqual(judge.count(res, "x", "y", "xi", "-", "CMMI10", True, 0.0, maths=True), "g")
        self.assertEqual((res["glyph"], res["maths_style"]), (1, 0))

    def test_judged_on_a_mathptmx_page(self):
        """\\mathrm{x} for the page's maths x is maths_style (marked on the reading's side: both faces are Nimbus);
        the lost italic of a text word stays style"""
        with tempfile.TemporaryDirectory(prefix="test-judge-s2-") as d:
            page = "Let $x + y$ be the \\textit{fields} of $u$ here."
            res, out = _accent_case(d, "ptm", page, "Let \\(\\mathrm{x} + y\\) be the fields of \\(u\\) here.",
                                    "\\usepackage{mathptmx}\n")
            g = [ln.split() for ln in out if ln.startswith("G ")]
            self.assertEqual([f[2] for f in g if f[-1] == "g"], ["x"], out)
            self.assertEqual((res["maths_style"], res["glyph"]), (1, 1))
            self.assertGreaterEqual(res["style"], 6, "f i e l d s: text italic lost, style")
            res, out = _accent_case(d, "ok", page, "Let \\(x + y\\) be the \\textit{fields} of \\(u\\) here.",
                                    "\\usepackage{mathptmx}\n")
            self.assertEqual((res["maths_style"], res["glyph"]), (0, 0), "a right reading")
            real = judge.MATHMARK, judge.INKOFF
            judge.MATHMARK, judge.INKOFF = "", ""
            try:
                _, bare = _accent_case(d, "bare", page, "Let \\(x + y\\) be the \\textit{fields} of \\(u\\) here.",
                                       "\\usepackage{mathptmx}\n")
            finally:
                judge.MATHMARK, judge.INKOFF = real
            ink = lambda o: [ln.split()[:10] for ln in o if ln.startswith(("G ", "U "))]
            self.assertEqual(ink(out), ink(bare), "the mark moves no ink")

    def test_judged_on_a_cm_page(self):
        """the page's CMMI i read as \\textit{i} (text, unmarked): maths by the page's font"""
        with tempfile.TemporaryDirectory(prefix="test-judge-s2-") as d:
            res, out = _accent_case(d, "cm", "for all $i$ we claim that $f$ holds", "for all \\textit{i} we claim that "
                                    "\\textit{f} holds")
            self.assertEqual((res["maths_style"], res["style"]), (2, 0), out)


class JudgeMathitFace(unittest.TestCase):
    """a reading's \\mathit is set in the face the page uses for it: Times italic where the page has one and no CMTI,
    CMTI otherwise (held-out lib:5ff8fa17ee85 p6: Nimbus italic subscripts read \\mathit{oi}, set in CMTI, were 53
    glyph findings). Both sides: the Times-italic page, and a Times page whose \\mathit is CMTI."""

    LINE = "Here $\\mathbf{e}_{\\mathit{oi}} \\cdot \\mathbf{E}_{\\mathit{i}} = A_{\\mathit{oa}}$ and \\textit{fields}."
    READ = "Here \\(\\mathbf{e}_{\\mathit{oi}} \\cdot \\mathbf{E}_{\\mathit{i}} = A_{\\mathit{oa}}\\) and \\textit{fields}."

    def case(self, d, name, preamble):
        res, out = _accent_case(d, name, self.LINE, self.READ, preamble)
        pre = judge.font_preamble(os.path.join(d, name, "page.pdf"), 1)[1]
        flagged = [ln for ln in out if ln.startswith("G ") and ln.split()[-1] == "g"]
        return res, pre, flagged

    def test_times_italic_page(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-mathit-") as d:
            res, pre, flagged = self.case(d, "ptm", "\\usepackage{times}\\DeclareMathAlphabet{\\mathit}{T1}{ptm}{m}{it}\n")
            self.assertIn(judge.MATHIT_PTM, pre)
            self.assertEqual((res["a_unpaired"], res["b_unpaired"], res["glyph"]), (0, 0, 0), flagged)
            # the same page judged with CM's \mathit: the subscripts are the finding this rule exists for
            real = judge.MATHIT_PTM
            judge.MATHIT_PTM = ""
            try:
                res0, _, flagged0 = self.case(d, "ptm0", "\\usepackage{times}\\DeclareMathAlphabet{\\mathit}{T1}{ptm}{m}{it}\n")
            finally:
                judge.MATHIT_PTM = real
            self.assertGreaterEqual(res0["glyph"], 5, "o, i, o, i, a set in CMTI against Nimbus italic")

    def test_times_page_with_cmti_keeps_cmti(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-mathit-") as d:
            res, pre, flagged = self.case(d, "cmti", "\\usepackage{times}\n")
            self.assertNotIn(judge.MATHIT_PTM, pre)
            self.assertEqual((res["a_unpaired"], res["b_unpaired"], res["glyph"]), (0, 0, 0), flagged)

    def test_cm_page_has_no_times_mathit(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-mathit-") as d:
            _accent_case(d, "cm", "Some \\textit{italic} text here.", "Some italic text here.")
            self.assertNotIn(judge.MATHIT_PTM, judge.font_preamble(os.path.join(d, "cm", "page.pdf"), 1)[1])

    def test_times_italic_names(self):
        for n in ("NimbusRomNo9L-ReguItal", "NimbusRomNo9L-MediItal", "NimbusRoman-Italic", "Times-Italic",
                  "TimesNewRomanPS-ItalicMT", "TeXGyreTermes-Italic", "utmri8a"):
            self.assertRegex(n, judge.TIMES_ITALIC)
        for n in ("NimbusRomNo9L-Regu", "Times-Roman", "CMTI10", "NimbusSanL-ReguItal", "LMRoman10-Italic"):
            self.assertNotRegex(n, judge.TIMES_ITALIC)


class FindingKind(unittest.TestCase):
    """a flagged pair: another character is a glyph finding whatever the faces (T-0158 gate, 1805.01788 p3: a reading's
    b for the page's a, LinLibertineI against LibertineMathMI, had read as style and left the residual 0)"""

    def test_kinds(self):
        self.assertEqual(judge.finding("a", "b", "i", "xi", 0), "glyph")
        self.assertEqual(judge.finding("a", "b", "i", "i", 0), "glyph")
        self.assertEqual(judge.finding("a", "b", "i", "xi", 1), "undecided")   # a face TeX cannot set, no name says a
        self.assertEqual(judge.finding("a", "b", "i", "xi", 1, trusted=True), "glyph")
        self.assertEqual(judge.finding("D", "=", "i", "xi", 1, right=True), "", "the shape says =, the text layer errs")
        self.assertEqual(judge.finding("&#xfffd;", "b", "i", "i", 1), "undecided", "an unnamed sign there")
        self.assertEqual(judge.finding("&#x3bc;", "&#xb5;", "i", "xi", 1), "", "two spellings")
        self.assertEqual(judge.finding("a", "a", "b", "-", 0), "style")     # bold lost
        self.assertEqual(judge.finding("a", "a", "b", "-", 1), "style")
        self.assertEqual(judge.finding("a", "a", "-", "-", 0), "glyph")
        self.assertEqual(judge.finding("a", "a", "-", "-", 1), "")
        self.assertEqual(judge.finding("t", "T", "c", "-", 0), "style")     # small caps lost
        self.assertEqual(judge.finding("E", "e", "-", "c", 0), "style")
        self.assertEqual(judge.finding("t", "T", "-", "-", 0), "glyph")     # a case error in one face
        self.assertEqual(judge.finding("t", "T", "i", "-", 0), "glyph")     # no small caps: another letter
        self.assertEqual(judge.finding("(", "&#xfffd;", "-", "x", 0), "style")   # unknown: the faces decide
        self.assertEqual(judge.finding("(", "&#xfffd;", "-", "-", 0), "glyph")


class GlyphNamed(unittest.TestCase):
    """a U+FFFD character read from its glyph's name (T-0158): the base of a TeX extension font's name after its size
    suffix; pieces and unknown names stay U+FFFD"""

    def test_names(self):
        self.assertEqual([judge.glyph_named(n) for n in ("parenleftbig", "parenrightBigg", "summationdisplay.1",
                                                          "summationtext", "radicalBig", "bracketleftbigg", "slashbig",
                                                          "intersectiontext", "hatwide", "tildewider")],
                         ["(", ")", "&#x2211;", "&#x2211;", "&#x221a;", "[", "/", "&#x22c2;", "&#x2c6;", "&#x2dc;"])
        # the vertical bar's pieces are | (stacked_pieces takes the rest of a stack); MathTime's italic capital Greek
        # and its vector arrow (eqlists' verified lines)
        self.assertEqual([judge.glyph_named(n) for n in ("vextendsingle", "vextenddouble", "Lambda1", "Gamma1",
                                                          "arrowrightnosp")],
                         ["|", "&#x2016;", "&#x39b;", "&#x393;", "&#x20d7;"])
        for n in ("barex", "parenlefttp", "bracketleftbt", "SI", "", None, "a", "Lambda", "Lambda2"):
            self.assertEqual(judge.glyph_named(n), "", n)

    def test_identified(self):
        cs = [("&#xfffd;", 10.0, 20.0, 9, 10, 12, 22, "CMEX10", 10.0), ("x", 15.0, 20.0, 14, 15, 17, 21, "CMMI10", 10.0),
              ("&#xfffd;", 30.0, 20.0, 29, 10, 32, 22, "CMEX10", 10.0)]
        traced = [("&#xfffd;", "parenleftbig", 10.0, 20.0, 0, 0), ("x", "x", 15.0, 20.0, 0, 0),    # (char, glyph name,
                  ("&#xfffd;", "barex", 30.0, 20.0, 0, 0)]                                          # origin, ...)
        got = judge.identified(cs, traced)
        self.assertEqual([c[0] for c in got], ["(", "x", "&#xfffd;"])
        self.assertEqual(got[0][1:], cs[0][1:])


class StackedPieces(unittest.TestCase):
    """an extensible bar's pieces beyond the paired one are that bar's, not unpaired glyphs (eqlists 22-0483 p44:
    \\left|..\\right| against the page's single |, each bar one page and two rendered glyphs unpaired)"""

    @staticmethod
    def g(ch, x0, y0, x1, y1, font):
        return (ch, x0, y1, x0, y0, x1, y1, font, 10.0)

    def test_a_stack_is_one_bar(self):
        page = self.g("|", 100, 50, 103, 61, "CMSY10")
        top, mid, bot = (self.g("|", 100, y, 103.5, y + 7, "CMEX10") for y in (48, 55, 62))
        far = self.g("|", 100, 80, 103.5, 87, "CMEX10")           # 11 pt below the stack: another bar
        text = self.g("|", 100, 69.5, 103.5, 76, "CMSY10")         # a CMSY | under it: a glyph of its own
        ua, ub, taken = judge.stacked_pieces([(page, top)], [], [bot, mid, far, text])
        self.assertEqual(taken, (0, 2))
        self.assertEqual(ub, [far, text])
        self.assertEqual(ua, [])

    def test_the_page_side_too_and_only_beside_a_pair(self):
        a1, a2 = self.g("|", 100, 48, 103, 55, "CMEX10"), self.g("|", 100, 55, 103, 62, "CMEX10")
        b1 = self.g("|", 100, 48, 103, 55, "CMEX10")
        ua, ub, taken = judge.stacked_pieces([(a1, b1)], [a2], [])
        self.assertEqual((ua, taken), ([], (1, 0)))
        ua, ub, taken = judge.stacked_pieces([], [a2], [b1])        # nothing paired: nothing taken
        self.assertEqual((ua, ub, taken), ([a2], [b1], (0, 0)))

    def test_a_built_delimiters_extenders_are_its_own(self):
        # held-out lib:2ffb2566c9f4 p78: the page's ( of Symbol's top, two extenders and bottom, TeX's of top and
        # bottom; the page's extenders were unpaired. Not another delimiter's (a ⎟ beside the ⎛), not in another
        # column, not where nothing of its delimiter paired, and a delimiter's top or bottom is never absorbed
        top, bot = self.g("&#x239b;", 100, 40, 104, 50, "Symbol"), self.g("&#x239d;", 100, 64, 104, 74, "Symbol")
        e1, e2 = self.g("&#x239c;", 100, 49, 104, 57, "Symbol"), self.g("&#x239c;", 100, 56, 104, 65, "Symbol")
        rt, rb = self.g("&#x239e;", 100, 40, 104, 50, "CMEX10"), self.g("&#x23a0;", 100, 50, 104, 60, "CMEX10")
        other = self.g("&#x239f;", 100, 49, 104, 57, "Symbol")          # a right extender on the left's column
        aside = self.g("&#x239c;", 140, 49, 144, 57, "Symbol")          # another column
        top2 = self.g("&#x239b;", 100, 75, 104, 85, "Symbol")          # a second top under the bottom: unpaired
        ua, ub, taken = judge.stacked_pieces([(top, rt), (bot, rb)], [e1, e2, other, aside, top2], [])
        self.assertEqual((ua, taken), ([other, aside, top2], (2, 0)))
        ua, ub, taken = judge.stacked_pieces([], [e1, e2], [])           # nothing of it paired
        self.assertEqual((ua, taken), ([e1, e2], (0, 0)))
        ua, ub, taken = judge.stacked_pieces([(rt, top)], [], [e1])     # the rendered side's too
        self.assertEqual((ub, taken), ([], (0, 1)))


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class RectsPackagesWhereUsed(unittest.TestCase):
    """end to end: formulas that compile only with one of rects.USED_BY read exact with them named, and a formula that
    needs none reads the same either way"""
    NEED = ("\\accentset{*}{x}+\\underaccent{\\bar}{y}=z", "\\hat{\\smash{\\bar{x}}}+b=c",
            "\\left(\\begin{array}{>{\\displaystyle}c|c}\\frac{a}{b}&c\\\\ d&\\frac{e}{f}\\end{array}\\right)",
            "\\ifthenelse{\\equal{a}{a}}{a+b}{c}=d", "\\mathlarger{x}+\\mathsmaller{y}=z",
            "\\left(\\begin{array}{c|c}a\\bigstrut&c\\\\ d&e\\bigstrut\\end{array}\\right)", "\\nicefrac{1}{2}+x=y")
    NONE = "\\hat{x}+\\left(\\begin{array}{c|c}a&c\\\\ d&e\\end{array}\\right)"

    def test_exact_with_them_and_not_compiled_without(self):
        fs, six = self.NEED + (self.NONE,), ",".join(rects.USED_BY)
        with tempfile.TemporaryDirectory(prefix="test-rects-used-") as d:
            with open(os.path.join(d, "p.tex"), "w") as fh:
                fh.write("\\documentclass[10pt]{article}\n\\usepackage{amsmath,amssymb,%s}\n\\pagestyle{empty}\n"
                         "\\begin{document}\n%s\n\\end{document}\n" % (six, "\\newpage\n".join("\\[ %s \\]\n" % f for f in fs)))
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "p.tex"], cwd=d, capture_output=True,
                           check=True)
            with open(os.path.join(d, "r.tsv"), "w") as fh:
                for names in (six, ""):
                    for k, f in enumerate(fs):
                        fh.write("\t".join(("s", "d", str(k + 1), "o%d" % k, "100", "100", "500", "220", f,
                                            os.path.join(d, "p.pdf"), names)) + "\n")
            out = [(o["status"], o["residual"]) for o in rects.judge_rects(os.path.join(d, "r.tsv"), os.path.join(d, "w"))]
            self.assertEqual(out[:len(fs)], [("OK", "0.0000")] * len(fs))
            self.assertEqual(out[len(fs):], [("NOT_COMPILED", "")] * len(self.NEED) + [("OK", "0.0000")])


class RectsUnit(unittest.TestCase):
    """inkcmp-judge --rects: the TSV, the reading it makes, and the residual's definition"""

    def test_latex_column_is_not_unescaped(self):
        with tempfile.TemporaryDirectory(prefix="test-rects-") as d:
            p = os.path.join(d, "r.tsv")
            with open(p, "w") as fh:
                fh.write("source\tdoc\tpage\tobj_id\tx0\ty0\tx1\ty1\tlatex\tpdf\n")
                fh.write("s\td\t1\to1\t1\t2\t3\t4\tX \\to \\theta\tx.pdf\n")
            rows = rects.read_rows(p)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["latex"], "X \\to \\theta")      # \to stays \to (it was a tab and "o")
            with open(p, "a") as fh:
                fh.write("s\td\t1\to1\t1\t2\t3\n")
            with self.assertRaises(ValueError):
                rects.read_rows(p)

    def test_unreadable_page_is_an_error_row(self):
        """a row whose page cannot be read is status ERROR; it does not stop the batch"""
        with tempfile.TemporaryDirectory(prefix="test-rects-bad-") as d:
            p = os.path.join(d, "r.tsv")
            with open(p, "w") as fh:
                fh.write("s\td\t1\to1\t1\t2\t3\t4\tx\t" + os.path.join(d, "missing.pdf") + "\n")
            out = rects.judge_rects(p, os.path.join(d, "w"))
            self.assertEqual([(o["status"], o["residual"], o["crop"]) for o in out], [("ERROR", "", "")])
            self.assertTrue(open(out[0]["judge_out"]).read().startswith("ERROR "))

    def test_packages_loaded_only_where_used(self):
        """USED_BY: a formula that uses none of their commands gets the preamble it had without them, byte for byte"""
        six = ",".join(rects.USED_BY)
        use = {"accents": ("\\accentset{a}{b}", "\\underaccent{\\bar}{x}", "\\undertilde{x}", "\\hat{\\smash{\\bar x}}",
                           "\\tilde {\\vphantom{b}\\dot{a}}"),
               "array": ("\\begin{array}{>{\\bf}c}a\\end{array}", "\\begin{array}[t]{c<{x}}a\\end{array}",
                         "\\begin{tabular}{c!{:}c}a\\end{tabular}", "\\begin{array}{m{1cm}}a\\end{array}",
                         "\\begin{array}{cb{1cm}}a\\end{array}", "\\bigstrut"),
               "ifthen": ("\\ifthenelse{\\equal{a}{b}}{c}{d}",), "bigstrut": ("x\\bigstrut[t]",),
               "relsize": ("\\mathlarger{x}", "\\mathsmaller{x}", "\\larger", "\\smaller[2]", "\\relsize{1}"),
               "nicefrac": ("\\nicefrac{1}{2}",)}
        self.assertEqual(set(use), set(rects.USED_BY))
        for name, cases in use.items():
            for t in cases:
                got = rects.packages({"packages": six, "latex": t})
                self.assertIn("\\usepackage{%s}" % name, got, t)
                others = {"array", "bigstrut"} if "bigstrut" in t else {name}
                self.assertEqual(got, "".join("\\usepackage{%s}" % n for n in rects.USED_BY if n in others), t)
                self.assertEqual(rects.packages({"packages": "bm", "latex": t}), "\\usepackage{bm}", "only a named one")
        for t in ("", "\\hat{x}", "\\hat x\\smash{\\bar y}", "\\hat{\\bar{x}}", "\\hat{\\smash{x}}", "\\hat{\\smash{\\bar x}",
                  "\\begin{array}{c|@{\\,}lp{1cm}}a>{b}\\end{array}", "\\begin{matrix}a<{b}\\end{matrix}", "\\frac{1}{2}",
                  "\\largersum", "\\strut", "{\\large x}", "\\mathring{a}", "\\begin{array"):
            for more in ({}, {"macros": "\\def\\x{y}"}, {"class": "amsart"}):
                for old in ("", "bm,mathtools"):
                    self.assertEqual(rects.packages(dict({"packages": old + "," + six, "latex": t}, **more)),
                                     rects.packages(dict({"packages": old, "latex": t}, **more)), (t, more, old))
        self.assertEqual(rects.packages({"packages": six, "latex": "\\half", "macros": "\\def\\half{\\nicefrac12}"}),
                         "\\usepackage{nicefrac}\\makeatletter \\def\\half{\\nicefrac12}\\makeatother ", "through a macro")

    def test_packages_column(self):
        """an optional eleventh column: the author's maths packages, in order, each once; a font package or any
        other is refused for its row only"""
        with tempfile.TemporaryDirectory(prefix="test-rects-pkg-") as d:
            p = os.path.join(d, "r.tsv")
            with open(p, "w") as fh:
                fh.write("source\tdoc\tpage\tobj_id\tx0\ty0\tx1\ty1\tlatex\tpdf\tpackages\n")
                fh.write("s\td\t1\to1\t1\t2\t3\t4\tx\tx.pdf\n")
                fh.write("s\td\t1\to2\t1\t2\t3\t4\tx\tx.pdf\t bm, mathtools,bm\n")
                fh.write("s\td\t1\to3\t1\t2\t3\t4\tx\tx.pdf\tbm,times\n")
            rows = rects.read_rows(p)
            self.assertEqual([r["packages"] for r in rows], ["", " bm, mathtools,bm", "bm,times"])
            self.assertEqual(rects.packages(rows[0]), "")
            self.assertEqual(rects.packages(rows[1]), "\\usepackage{bm}\\usepackage{mathtools}")
            with self.assertRaises(ValueError):
                rects.packages(rows[2])                                    # times chooses the face
            alpha = "\\DeclareMathAlphabet{\\mathstscr}{LS1}{stixscr}{m}{n}"
            self.assertEqual(rects.packages({"packages": "commath", "alphabets": alpha + " " + alpha}),
                             "\\usepackage{commath}\\ifcsname T@LS1\\endcsname\\else\\DeclareFontEncoding{LS1}{}{}"
                             "\\DeclareFontSubstitution{LS1}{stixscr}{m}{n}\\fi" + alpha)
            for bad in ("\\DeclareMathAlphabet{\\x}{LS1}{stixscr}{m}{n}\\input{y}", "\\def\\x{y}",
                        "\\DeclareMathAlphabet{\\x}{LS1}{stix scr}{m}{n}", "\\DeclareMathAlphabet{\\x}{LS1}{a}{m}"):
                with self.assertRaises(ValueError, msg=bad):
                    rects.packages({"packages": "", "alphabets": bad})
            with open(p, "a") as fh:
                fh.write("s\td\t1\to1\t1\t2\t3\t4\tx\tx.pdf\tbm\t\t\\def\\a{b}\tamsart\t1,2,3,4\textra\n")   # 16 columns
            with self.assertRaises(ValueError):
                rects.read_rows(p)

    def test_maths_fonts_by_name(self):
        """mathpazo and MnSymbol by their own fonts' names; a Palatino page in CM maths keeps CM"""
        self.assertEqual(judge.maths_packages(["URWPalladioL-Roma", "PazoMath-Italic", "MnSymbol10"]),
                         ["\\usepackage{mathpazo}", "\\usepackage{MnSymbol}"])
        self.assertEqual(judge.maths_packages(["URWPalladioL-Roma", "CMMI10", "CMSY10"]), [])

    def test_delimiters(self):
        for t in ("$x$", "\\[x\\]", "\\(x\\)", "\\begin{equation}x\\end{equation}", "\\begin{align*}x\\end{align*}"):
            self.assertTrue(rects.DELIMITED.match(t), t)
        for t in ("x = 1", "\\frac{a}{b}", "\\begin{aligned}x\\end{aligned}"):
            self.assertFalse(rects.DELIMITED.match(t), t)

    def test_residual(self):
        c = dict(glyphs=20, no_outline=1, unpaired_A=2, glyph=3, unpaired_B=4, rules_a=2, rules_missing=1,
                 rules_invented=1, unmeasurable=0, a_glyphs=5000)           # a_glyphs is the whole page's: unused
        self.assertEqual(rects.rect_glyphs(c), 23)
        self.assertEqual(rects.residual(c, "OK"), ("OK", "%.4f" % ((3 + 3 + 4 + 1 + 1) / 25)))
        # unmeasurable glyphs stay in the denominator (CONTRACT, 2026-11-22): 22 unpaired over 58, not over 58 - 45
        mt = dict(glyphs=36, no_outline=0, unpaired_A=22, glyph=0, unpaired_B=22, rules_a=0, unmeasurable=45)
        self.assertEqual(rects.residual(mt, "OK"), ("OK", "%.4f" % (44 / 58)))
        self.assertEqual(rects.residual(dict(c, not_compiled=1), "OK"), ("NOT_COMPILED", ""))
        self.assertEqual(rects.residual(dict(glyphs=0, rules_a=0), "NO_TEXT"), ("NO_TEXT", ""))
        self.assertEqual(rects.residual({}, ""), ("ERROR", ""))


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS + ("pdftoppm",)), "needs " + ", ".join(TOOLS))
class JudgeRects(unittest.TestCase):
    """one rectangle judged alone: its own LaTeX reads 0, one symbol changed reads more, and a rule outside the
    rectangle (a centred inline fraction's bar above it) is no finding of it"""

    def test_own_latex_and_one_symbol(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-rects-") as d:
            eq = "\\frac{a_{i1}}{r_{i1}} = \\sum_{j=1}^{n} x_j"
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[10pt]{article}\n\\usepackage{amsmath}\\pagestyle{empty}\n\\begin{document}\n"
                         "Text above.\n\n\\centerline{$\\frac{1}{2}$}\n\\[" + eq + "\\]\nMore text.\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True,
                               check=True).stdout
            bs = [tuple(float(v) for v in m) for m in WORD.findall(x)]
            # pdftotext's lines: "Text above.", the fraction's 1 and 2, the display in 7 pieces, "More text."
            self.assertEqual(len(bs), 11, bs)
            mid = bs[3:-1]
            self.assertGreater(min(v[1] for v in mid), bs[2][3], "the fraction lies above the display")
            b = (min(v[0] for v in mid) - 2, min(v[1] for v in mid) - 2, max(v[2] for v in mid) + 2,
                 max(v[3] for v in mid) + 2)
            tsv = os.path.join(d, "r.tsv")
            with open(tsv, "w") as fh:
                for src, t in (("own", eq), ("one", eq.replace("a_{i1}", "b_{i1}"))):
                    fh.write("\t".join([src, "fx", "1", src] + ["%.2f" % v for v in b] + [t, pdf]) + "\n")
            out = rects.judge_rects(tsv, os.path.join(d, "w"))
            own, one = out
            self.assertEqual((own["status"], own["residual"]), ("OK", "0.0000"), own)
            self.assertEqual(own["rules_missing"], 0, "the fraction bar above is not the rectangle's")
            self.assertGreaterEqual(own["rules_a"], 1, "the fraction bar is")
            self.assertGreater(float(one["residual"]), 0.02, one)            # b for a: a finding, paired or not
            self.assertGreater(one["glyph"] + one["unpaired_A"] + one["unpaired_B"], 0, one)
            self.assertTrue(os.path.getsize(own["crop"]) > 0)


    def test_author_package(self):
        """\\bm without its package does not compile; with packages=bm it is set and reads 0 (eqlists-37's ask)"""
        with tempfile.TemporaryDirectory(prefix="test-judge-rects-pkg-") as d:
            eq = "\\bm{x} + \\bm{\\alpha} = y"
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[10pt]{article}\n\\usepackage{amsmath,bm}\\pagestyle{empty}\n"
                         "\\begin{document}\nText above.\n\\[" + eq + "\\]\nMore text.\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True,
                               check=True).stdout
            bs = sorted((tuple(float(v) for v in m) for m in WORD.findall(x)), key=lambda v: v[1])
            mid = bs[1:-1]
            b = (min(v[0] for v in mid) - 2, min(v[1] for v in mid) - 2, max(v[2] for v in mid) + 2,
                 max(v[3] for v in mid) + 2)
            tsv = os.path.join(d, "r.tsv")
            with open(tsv, "w") as fh:
                for src, pk in (("none", None), ("bm", "bm")):
                    fh.write("\t".join([src, "fx", "1", src] + ["%.2f" % v for v in b] + [eq, pdf]
                                       + ([pk] if pk else [])) + "\n")
            none, bm = rects.judge_rects(tsv, os.path.join(d, "w"))
            self.assertEqual(none["status"], "NOT_COMPILED", none)
            self.assertEqual((bm["status"], bm["residual"]), ("OK", "0.0000"), bm)

    def test_packages_that_break_a_row_are_dropped(self):
        """the author's packages add and never take away: mathtools v1.31 stops `&\\operatorname*` at the start of an
        aligned cell, so that row is judged again without it and reads 0; a row that fails either way stays
        NOT_COMPILED with one judge.out (eqlists 1901.06950 p6: 8 ink-exact rows lost to the packages column)"""
        eq = "\\begin{aligned}&\\operatorname*{N}(0, 1)\\end{aligned}"
        with tempfile.TemporaryDirectory(prefix="test-judge-rects-drop-") as d:
            with open(os.path.join(d, "probe.tex"), "w") as fh:
                fh.write("\\documentclass{article}\\usepackage{mathtools}\\begin{document}$" + eq + "$\\end{document}\n")
            if subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error", "probe.tex"],
                              cwd=d, capture_output=True).returncode == 0:
                self.skipTest("this mathtools sets &\\operatorname* in aligned")
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[10pt]{article}\n\\usepackage{amsmath}\\pagestyle{empty}\n"
                         "\\begin{document}\nText above.\n\\[" + eq + "\\]\nMore text.\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True,
                               check=True).stdout
            bs = sorted((tuple(float(v) for v in m) for m in WORD.findall(x)), key=lambda v: v[1])
            mid = bs[1:-1]
            b = (min(v[0] for v in mid) - 2, min(v[1] for v in mid) - 2, max(v[2] for v in mid) + 2,
                 max(v[3] for v in mid) + 2)
            tsv = os.path.join(d, "r.tsv")
            with open(tsv, "w") as fh:
                for src, latex in (("drop", eq), ("broken", "\\frac{x")):
                    fh.write("\t".join([src, "fx", "1", src] + ["%.2f" % v for v in b] + [latex, pdf, "mathtools"]) + "\n")
                # dropping the packages keeps the class (eqlists 1407.4737 p19: two amsart rows came back in article)
                fh.write("\t".join(["ams", "fx", "1", "ams"] + ["%.2f" % v for v in b] + [eq, pdf, "mathtools", "",
                                                                                            "", "[11pt]{amsart}"]) + "\n")
            drop, broken, ams = rects.judge_rects(tsv, os.path.join(d, "w"))
            self.assertEqual((ams["status"], ams["class_used"]), ("OK", "amsart"), ams)
            self.assertEqual(drop["class_used"], "article")
            self.assertEqual((drop["status"], drop["residual"]), ("OK", "0.0000"), drop)
            with open(drop["judge_out"]) as fh:
                self.assertTrue(fh.readline().startswith("# judged without the author's packages"))
            self.assertTrue(os.path.exists(os.path.join(d, "w", "r0", "judge.packages.out")))
            self.assertEqual(broken["status"], "NOT_COMPILED", broken)
            self.assertFalse(os.path.exists(os.path.join(d, "w", "r1", "judge.packages.out")))

    def test_accent_the_page_lacks(self):
        """an accent the reading adds over a bare letter pairs with the page's ink there and must find ink: the page's
        Map_Z read Map_{\\hat Z} is not 0, its plain reading is (eqlists 2103.01507 p118: both read 0, xor 29 solid 2
        per hat). The 7 pt hat's XOR against blank paper is 22 px, solid 2: under THRESHOLD, flagged only by
        accent_on_ink (a 10 pt hat here is solid 11 and flagged without it)"""
        with tempfile.TemporaryDirectory(prefix="test-judge-rects-acc-") as d:
            eq = "\\operatorname{Map}_Z(Z; X)"
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[10pt]{article}\n\\usepackage{amsmath}\\pagestyle{empty}\n"
                         "\\begin{document}\nText above.\n\\[" + eq + "\\]\nMore text.\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True,
                               check=True).stdout
            bs = sorted((tuple(float(v) for v in m) for m in WORD.findall(x)), key=lambda v: v[1])
            mid = bs[1:-1]
            b = (min(v[0] for v in mid) - 2, min(v[1] for v in mid) - 6, max(v[2] for v in mid) + 2,
                 max(v[3] for v in mid) + 2)
            tsv = os.path.join(d, "r.tsv")
            rows = (("plain", eq), ("hats", "\\operatorname{Map}_{\\hat{Z}}(Z; X)"))
            with open(tsv, "w") as fh:
                for src, latex in rows:
                    fh.write("\t".join([src, "fx", "1", src] + ["%.2f" % v for v in b] + [latex, pdf]) + "\n")
            plain, hats = rects.judge_rects(tsv, os.path.join(d, "w"))
            self.assertEqual((plain["status"], plain["residual"]), ("OK", "0.0000"), plain)
            self.assertEqual(hats["status"], "OK", hats)
            self.assertEqual(int(hats["glyph"]), 1, hats)
            self.assertGreater(float(hats["residual"]), 0.0, hats)
            with open(hats["judge_out"]) as fh:
                self.assertIn("accents_on_ink 1", fh.read())

    def test_a_second_accent_is_not_on_the_pages_one(self):
        """a reading's accent the page lacks may not pair with ink the page has as an accent glyph: t_{\\bar{\\bar 0}}
        against the page's t_{\\bar 0} read exact, its inner bar placed on the page macron the outer bar had paired
        (eqlists 1908.11682 p4, XOR 16 solid 0); it is unpaired. The single bar stays exact"""
        with tempfile.TemporaryDirectory(prefix="test-judge-rects-bb-", dir=os.environ.get("TMPDIR")) as d:
            eq = "t_{\\bar{0}} (x, n) = \\sum_{i=2}^{m} t_{\\bar{0}}"
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[10pt]{article}\n\\usepackage{amsmath}\\pagestyle{empty}\n"
                         "\\begin{document}\nText above.\n\\[" + eq + "\\]\nMore text.\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True,
                               check=True).stdout
            bs = sorted((tuple(float(v) for v in m) for m in WORD.findall(x)), key=lambda v: v[1])
            mid = bs[1:-1]
            b = (min(v[0] for v in mid) - 2, min(v[1] for v in mid) - 6, max(v[2] for v in mid) + 2,
                 max(v[3] for v in mid) + 2)
            tsv = os.path.join(d, "r.tsv")
            with open(tsv, "w") as fh:
                for src, latex in (("one", eq), ("two", eq.replace("\\bar{0}", "\\bar{\\bar{0}}"))):
                    fh.write("\t".join([src, "fx", "1", src] + ["%.2f" % v for v in b] + [latex, pdf]) + "\n")
            one, two = rects.judge_rects(tsv, os.path.join(d, "w"))
        self.assertEqual((one["status"], one["residual"]), ("OK", "0.0000"), one)
        self.assertGreater(float(two["residual"]), 0.0, two)
        self.assertEqual(int(two["unpaired_B"]), 2, two)

    def test_a_quad_for_the_pages_qquad_is_a_finding(self):
        """each glyph is compared at its own origin, so a spacing error read 0: 2205.13449v2 p12's display (eqlists
        |44 and |46) set with \\quad for the page's \\qquad (HPLACE, `hplaced`). The \\qquad reading stays exact"""
        with tempfile.TemporaryDirectory(prefix="test-judge-rects-qq-", dir=os.environ.get("TMPDIR")) as d:
            eq = "C_{(2s-1)}=0,\\qquad s=1, 2, \\ldots, k."
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[10pt]{article}\n\\usepackage{amsmath}\\pagestyle{empty}\n"
                         "\\begin{document}\nText above.\n\\[" + eq + "\\]\nMore text.\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True,
                               check=True).stdout
            bs = sorted((tuple(float(v) for v in m) for m in WORD.findall(x)), key=lambda v: v[1])
            mid = bs[1:-1]
            b = (min(v[0] for v in mid) - 2, min(v[1] for v in mid) - 6, max(v[2] for v in mid) + 2,
                 max(v[3] for v in mid) + 2)
            tsv = os.path.join(d, "r.tsv")
            with open(tsv, "w") as fh:
                for src, latex in (("qquad", eq), ("quad", "C_{(2s-1)}=0, \\quad s=1,2,\\ldots,k.")):
                    fh.write("\t".join([src, "fx", "1", src] + ["%.2f" % v for v in b] + [latex, pdf]) + "\n")
            qq, q = rects.judge_rects(tsv, os.path.join(d, "w"))
            with open(q["judge_out"]) as fh:
                out = fh.read()
        self.assertEqual((qq["status"], qq["residual"]), ("OK", "0.0000"), qq)
        self.assertGreater(float(q["residual"]), 0.0, q)
        self.assertIn("misspaced 1 ", out)
        h = [ln.split() for ln in out.splitlines() if ln.startswith("H ")]
        self.assertEqual(len(h), 1, out)
        self.assertEqual(h[0][2], "s")                  # the first glyph after the gap, once
        self.assertLess(float(h[0][3]), -judge.HPLACE)  # set further left than the page has it

    def test_a_revtex_array_is_set_with_its_column_gap(self):
        """a revtex row is set in article with revtex's \\arraycolsep (3pt, article's 5pt): its array reads exact, where
        set in article it read a 0.4 em step in each column (eqlists hs-stage-a2, 0802.3344: 27 rows). revtex itself
        never ends a standalone line box"""
        with tempfile.TemporaryDirectory(prefix="test-judge-rects-revtex-", dir=os.environ.get("TMPDIR")) as d:
            eq = "\\left(\\begin{array}{ccc} a & b & c \\\\ d & e & f \\end{array}\\right)"
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[prd,amsmath,amssymb]{revtex4-1}\n\\pagestyle{empty}\n"
                         "\\begin{document}\nText above.\n\\[" + eq + "\\]\nMore text.\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True,
                               check=True).stdout
            bs = sorted((tuple(float(v) for v in m) for m in WORD.findall(x)), key=lambda v: v[1])
            mid = bs[1:-1]
            b = (min(v[0] for v in mid) - 6, min(v[1] for v in mid) - 8, max(v[2] for v in mid) + 6,
                 max(v[3] for v in mid) + 8)
            tsv = os.path.join(d, "r.tsv")
            with open(tsv, "w") as fh:
                for src, cls in (("revtex", "[prd,amsmath,amssymb]{revtex4-1}"), ("article", "")):
                    fh.write("\t".join([src, "fx", "1", src] + ["%.2f" % v for v in b] + [eq, pdf, "", "", "", cls])
                             + "\n")
            rev, art = rects.judge_rects(tsv, os.path.join(d, "w"))
            with open(art["judge_out"]) as fh:
                hs = [ln for ln in fh if ln.startswith("H ")]
        self.assertEqual((rev["status"], rev["residual"], rev["class_used"]), ("OK", "0.0000", "revtex4-1"), rev)
        self.assertEqual(art["class_used"], "article")
        self.assertGreater(float(art["residual"]), 0.0, art)
        self.assertTrue(hs and all(abs(float(h.split()[3]) - 0.4) < 0.02 for h in hs), hs)

    def test_a_neighbours_offset_is_not_the_glyphs_shape(self):
        """OWN_INK: a pair drawn from outlines on both sides is scored on its own ink. The page sets V 3 mu into A; the
        reading sets A and V apart, V 0.17 em off (under HPLACE): exact. With the neighbours in the window, V's ink at
        another offset flagged A or V (eqlists near misses, arxiv.2004.05631v1: Palladio v beside a bar)"""
        with tempfile.TemporaryDirectory(prefix="test-judge-rects-own-", dir=os.environ.get("TMPDIR")) as d:
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[10pt]{article}\n\\usepackage{amsmath}\\pagestyle{empty}\n"
                         "\\begin{document}\nText above.\n\\[ \\mathrm{A}\\mkern-3mu\\mathrm{V}\\mathrm{A}\\mkern-3mu\\mathrm{V} \\]\nMore text.\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True,
                               check=True).stdout
            bs = sorted((tuple(float(v) for v in m) for m in WORD.findall(x)), key=lambda v: v[1])
            mid = bs[1:-1]
            b = (min(v[0] for v in mid) - 6, min(v[1] for v in mid) - 8, max(v[2] for v in mid) + 6,
                 max(v[3] for v in mid) + 8)
            eq = "\\mathrm{A}\\mathrm{V}\\mathrm{A}\\mathrm{V}"
            tsv = os.path.join(d, "r.tsv")
            with open(tsv, "w") as fh:
                fh.write("\t".join(["apart", "fx", "1", "apart"] + ["%.2f" % v for v in b] + [eq, pdf]) + "\n")
            rows = {}
            for own in (True, False):
                with mock.patch.object(judge, "OWN_INK", own):
                    r, = rects.judge_rects(tsv, os.path.join(d, "w%d" % own))
                with open(r["judge_out"]) as fh:
                    hs = [ln for ln in fh if ln.startswith("H ")]
                rows[own] = (r, hs)
        own, hs = rows[True]
        self.assertEqual((own["status"], own["residual"], own["glyph"]), ("OK", "0.0000", 0), own)
        self.assertEqual(hs, [])
        old = rows[False][0]
        self.assertEqual(old["status"], "OK", old)
        self.assertGreater(int(old["glyph"]), 0, old)

    def test_a_wider_reading_glyph_is_scored_whole(self):
        """OWN_WINDOW: the page prints M_{n x r}, the reading M_{m x r}. The window held the page's n alone, so the m's
        first two arches lay over the n and its third went uncounted: residual 0 (eqlists fp-letter, arxiv.2309.13736
        p15, 12 pt). With the reading's quad in the window the m is a glyph finding"""
        with tempfile.TemporaryDirectory(prefix="test-judge-rects-win-", dir=os.environ.get("TMPDIR")) as d:
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[12pt]{article}\n\\usepackage{amsmath}\\pagestyle{empty}\n"
                         "\\begin{document}\nText above.\n\\[ M_{n\\times r} \\]\nMore text.\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True,
                               check=True).stdout
            bs = sorted((tuple(float(v) for v in m) for m in WORD.findall(x)), key=lambda v: v[1])
            mid = bs[1:-1]
            b = (min(v[0] for v in mid) - 6, min(v[1] for v in mid) - 8, max(v[2] for v in mid) + 6,
                 max(v[3] for v in mid) + 8)
            tsv = os.path.join(d, "r.tsv")
            with open(tsv, "w") as fh:
                fh.write("\t".join(["mn", "fx", "1", "mn"] + ["%.2f" % v for v in b] + ["M_{m\\times r}", pdf]) + "\n")
            rows = {}
            for wide in (True, False):
                with mock.patch.object(judge, "OWN_WINDOW", wide):
                    r, = rects.judge_rects(tsv, os.path.join(d, "w%d" % wide))
                with open(r["judge_out"]) as fh:
                    gs = [ln.split() for ln in fh if ln.startswith("G ") and ln.split()[2:4] == ["n", "m"]]
                rows[wide] = (r, gs)
        new, gs = rows[True]
        self.assertEqual(new["status"], "OK", new)
        self.assertEqual(len(gs), 1, gs)
        self.assertEqual((gs[0][8], gs[0][-1]), ("1", "g"), gs)
        self.assertGreater(float(new["residual"]), 0.0, new)
        old, gs = rows[False]
        self.assertEqual(old["status"], "OK", old)
        self.assertEqual(len(gs), 1, gs)
        self.assertEqual(gs[0][-1], "-", gs)          # the defect: the m went uncounted
        self.assertEqual(old["residual"], "0.0000", old)

    def test_a_glyph_names_other_name_gives_its_character(self):
        """Adobe's list gives U+00B7 two names, middot first; MathTime's MTSY names its centred dot periodcentered.
        name_char read the first names only, so a reading's period for that dot was not twin_strict, and in a face
        TeX cannot set it counted as nothing (held-out lib:daabfbd3281b p32, MathPix's \\ldots for \\cdots)"""
        if not judge.setter_mod.agl():
            self.skipTest("kpsewhich finds no glyphlist.txt")
        self.assertEqual(judge.setter_mod.agl()["\u00b7"], "middot")     # the first name is the other one
        self.assertEqual(judge.name_char("periodcentered"), "\u00b7")
        self.assertEqual(judge.name_char("middot"), "\u00b7")
        self.assertTrue(judge.twin_strict("&#xb7;", ".", "periodcentered"))
        self.assertFalse(judge.twin_strict("&#xb7;", ".", "period"))
        self.assertEqual(judge.finding("&#xb7;", ".", "x", "xi", 1, judge.twin_strict("&#xb7;", ".", "periodcentered")),
                         "glyph")

    def test_one_symbol_for_two_macros(self):
        """mathptmx has one epsilon: a page's ϵ read \\epsilon is not an error (held-out164 rph8-g15q p8)"""
        sym, eps, var = "ABCDEF+StandardSymL-Slant_167", "&#x3f5;", "&#x3b5;"
        one = judge.one_symbol
        self.assertTrue(judge.twin_strict(eps, var, "epsilon1"))                 # what flagged it
        self.assertTrue(one(eps, var, sym, r"the threshold \(\epsilon\), then"))
        self.assertTrue(one(eps, var, sym, r"\(\epsilon_{1} > \varepsilon\)"))   # both macros: one glyph, no telling
        self.assertFalse(one(eps, var, sym, r"the threshold \(\varepsilon\)"))   # the wrong macro stays an error
        self.assertFalse(one(eps, var, sym, r"\(\epsilonx\)"))
        self.assertFalse(one(eps, var, "CMMI10", r"\(\epsilon\)"))               # CM has both glyphs
        self.assertFalse(one(var, eps, sym, r"\(\epsilon\)"))
        self.assertTrue(one("&#x3f1;", "&#x3c1;", sym, r"\(\varrho\)"))
        self.assertFalse(one("&#x3f1;", "&#x3c1;", sym, r"\(\rho\)"))
        self.assertFalse(one("c", var, sym, r"\(\epsilon\)"))

    def test_a_math_letters_name_gives_its_letter(self):
        """LibertineMathMI names its italic i u1D456, the MATHEMATICAL ITALIC SMALL I: the page's i. Not taken for one,
        the name confirmed nothing and the pair kept THRESHOLD, set for two glyphs of one character: a reading's
        \\mathbf{v}_I for v_i at 6.6 pt, solid 5, read exact (arxiv.2603.01471 p4, a planted error)"""
        self.assertTrue(judge.twin_strict("i", "I", "u1D456"))
        self.assertFalse(judge.twin_strict("i", "i", "u1D456"))
        self.assertFalse(judge.twin_strict("j", "I", "u1D456"), "a name that says another letter confirms nothing")
        self.assertTrue(judge.twin_strict("&#x3c6;", "&#x3d5;", "u1D711"))                  # \\varphi, and not \\phi
        self.assertFalse(judge.twin_strict("&#x3d5;", "&#x3c6;", "u1D711"))
        # a page whose map keeps the code's low 16 bits only (arxiv.2306.04271 p4: U+D45B for U+1D45B)
        self.assertTrue(judge.twin_strict("&#xd45b;", "m", "u1D45B"))
        self.assertFalse(judge.twin_strict("&#xd45b;", "n", "u1D45B"))
        self.assertTrue(judge.glyph_flag(5, (0, 0), "i", "I", judge.twin_strict("i", "I", "u1D456"), 11))
        unnamed = judge.letter_unnamed
        self.assertEqual([unnamed(*x) for x in (("i", "u1D456"), ("&#xd456;", "u1D456"), ("i", "i"), ("2", "g17"), ("&#x2212;", ""),
                                                ("&#x2c6;", "hatwide"))], [False] * 6)
        self.assertEqual([unnamed(*x) for x in (("i", "g17"), ("i", ""), ("D", "lscript"), ("f", "fi"))], [True] * 4)

    def test_a_tex_fonts_own_names_give_their_letters(self):
        """CMMI's lscript, epsilon1, phi1, rho1 and MSBM's planckover2pi1 stand in no list of Adobe's, or for another
        letter there (phi1 is the PHI SYMBOL to Adobe, \\varphi to TeX). A reading's c for \\epsilon and h for \\hbar
        read exact at THRESHOLD (arxiv.2110.03469 p20, arxiv.2602.14075v1 p7, 1411.5002 p5: 5 of 164 planted)"""
        for name, c, wrong in (("lscript", "&#x2113;", "l"), ("epsilon1", "&#x3f5;", "c"), ("phi1", "&#x3c6;", "&#x3d5;"),
                               ("rho1", "&#x3f1;", "p"), ("planckover2pi1", "&#x210f;", "h"), ("Rfractur", "&#x211c;", "R")):
            self.assertTrue(judge.twin_strict(c, wrong, name), name)
            self.assertFalse(judge.twin_strict(c, c, name), name)
            self.assertFalse(judge.letter_unnamed(c, name), name)
            self.assertFalse(judge.twin_strict("D", wrong, name), "a page character the name does not give: " + name)
        # cmmi10's epsilon1 mapped to U+01EB by many producers: \\epsilon is no other letter there, c is
        self.assertFalse(judge.twin_strict("&#x1eb;", "&#x3f5;", "epsilon1"))
        self.assertTrue(judge.twin_strict("&#x1eb;", "c", "epsilon1"))
        # Adobe's reading of phi1 stays confirmed where the page's own map says so
        self.assertTrue(judge.twin_strict("&#x3d5;", "&#x3c6;", "phi1"))

    def test_an_h_for_hbar_is_told_by_its_bar(self):
        """\\hbar's bar is thinner than two pixels: h read for it, xor 17 to 20 in a piece of 12, has no solid block
        (arxiv.2207.03560 p11, arxiv.2307.11927 p1, 1411.5002 p5: exact, the glyph's name confirming the page's)"""
        for t, tb, name in (("&#x210f;", "h", "planckover2pi1"), ("h", "&#x210f;", "h"), ("&#x127;", "h", "hbar")):
            strict = judge.twin_strict(t, tb, name)
            self.assertTrue(strict, name)
            self.assertTrue(judge.glyph_flag(0, (1, 1), t, tb, strict, 12), name)
            self.assertFalse(judge.glyph_flag(0, (1, 1), t, t, judge.twin_strict(t, t, name), 12), "one letter")

    def test_the_authors_display_alignment_is_set(self):
        """a reading that is the author's own eqnarray* (align*, ...) compiles and reads exact, its & an alignment's and
        its cells maths (eqlists hs-stage-a2: 35 of 37 such readings were NOT_COMPILED, the maths mark's whatsit between
        $$ and the \\halign; then each & was set as text)"""
        with tempfile.TemporaryDirectory(prefix="test-judge-rects-eqn-", dir=os.environ.get("TMPDIR")) as d:
            eq = "\\begin{eqnarray*}x &=& a+b \\\\ y &=& c\\end{eqnarray*}"
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[10pt]{article}\n\\usepackage{amsmath}\\pagestyle{empty}\n"
                         "\\begin{document}\nText above.\n" + eq + "\nMore text.\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True,
                               check=True).stdout
            bs = sorted((tuple(float(v) for v in m) for m in WORD.findall(x)), key=lambda v: v[1])
            mid = bs[1:-1]
            b = (min(v[0] for v in mid) - 2, min(v[1] for v in mid) - 6, max(v[2] for v in mid) + 2,
                 max(v[3] for v in mid) + 2)
            tsv = os.path.join(d, "r.tsv")
            with open(tsv, "w") as fh:
                for src, latex in (("own", eq), ("aligned", "\\begin{aligned}x &=& a+b \\\\ y &=& c\\end{aligned}")):
                    fh.write("\t".join([src, "fx", "1", src] + ["%.2f" % v for v in b] + [latex, pdf]) + "\n")
            own, rewrite = rects.judge_rects(tsv, os.path.join(d, "w"))
            with open(own["judge_out"]) as fh:
                out = fh.read()
        self.assertEqual((own["status"], own["residual"], own["tex_errors"]), ("OK", "0.0000", ""), own)
        self.assertIn("maths_style 0 ", out)            # its cells marked as maths
        self.assertEqual(rewrite["status"], "OK", rewrite)

    def test_hplaced(self):
        """the step is the pair's origin offset less its left neighbour's, over its size; a neighbour counts on the
        page's row and the reading's, in the same order, and not where skipped"""
        g = lambda ch, x, y, z=10.0: (ch, x, y, x, y - z * 0.7, x + z * 0.5, y, "CMR10", z)
        page = [g("a", 0, 100), g("b", 10, 100), g("c", 30, 100)]
        rd = [g("a", 0, 50), g("b", 10, 50), g("c", 20, 50)]         # c set 10 pt (1 em) further left
        self.assertEqual(judge.hplaced(list(zip(page, rd))), [0.0, 0.0, -1.0])
        self.assertEqual(judge.hplaced(list(zip(page, rd)), skip={id(page[1])})[2], -1.0)   # a's step then
        self.assertEqual(judge.hplaced(list(zip(page, rd)), skip={id(page[2])})[2], 0.0)
        cross = [g("a", 0, 50), g("b", 25, 50), g("c", 20, 50)]      # b paired across c: says nothing of c's gap
        self.assertEqual(judge.hplaced(list(zip(page, cross)))[2], -1.0)
        row = [g("a", 0, 50), g("b", 15, 70), g("c", 20, 50)]        # b on another row of the reading (off b: -1.5)
        self.assertEqual(judge.hplaced(list(zip(page, row)))[2], -1.0)
        below = [g("a", 0, 100), g("b", 10, 120), g("c", 30, 100)]   # on the page, b is on another row, and on the
        rb = [g("a", 0, 50), g("b", 15, 70), g("c", 20, 50)]         # reading's likewise (its offset c's): off b -1.5
        self.assertEqual(judge.hplaced(list(zip(below, rb)))[2], -1.0)
        # the gap holds more than the space: a neighbour of another width (a stand-in's), a glyph paired with nothing
        wide = [g("a", 0, 50), g("b", 10, 50, 12.0), g("c", 20, 50)]
        wide[1] = ("b", 10, 50, 10, 41.6, 16, 50, "CMR10", 10.0)   # its quad 6 pt wide, the page's 5
        self.assertEqual(judge.hplaced(list(zip(page, wide)))[2], 0.0)
        self.assertEqual(judge.hplaced(list(zip(page, rd)), ca=page + [g("x", 20, 100)])[2], 0.0)
        self.assertEqual(judge.hplaced(list(zip(page, rd)), cb=rd + [g("x", 15, 50)])[2], 0.0)
        self.assertEqual(judge.hplaced(list(zip(page, rd)), ca=page + [g("x", 20, 130)])[2], 0.0)   # on any row
        self.assertEqual(judge.hplaced(list(zip(page, rd)), cb=rd + [g("x", 15, 80)])[2], -1.0)   # the reading's: its row
        self.assertEqual(judge.hplaced(list(zip(page, rd)), ca=page + [g("x", 35, 100)])[2], -1.0)  # right of it
        fffd = [g("a", 0, 100), g("&#xfffd;", 10, 100), g("c", 30, 100)]   # a glyph pdftotext could not name
        self.assertEqual(judge.hplaced(list(zip(fffd, rd)))[2], 0.0)
        far = [g("a", 0, 100), g("b", 10, 100), g("c", 50, 100)]      # a column gap: 3.5 em past b's quad
        self.assertEqual(judge.hplaced(list(zip(far, rd)))[2], 0.0)
        near = [g("a", 0, 100), g("b", 10, 100), g("c", 39, 100)]     # 2.4 em past it: a \\qquad and more is measured
        self.assertEqual(judge.hplaced(list(zip(near, rd)))[2], -1.9)
        self.assertEqual(judge.hplaced(list(zip(rd, far)))[2], 0.0)   # the reading's gap as well

    def test_accent_on_ink_both_sides(self):
        """accent_on_ink: a drawn hat's stroke (29 x 9 px quad, a 2 px chevron) is ink against its XOR of 29, blank
        paper is not; a pair with no XOR is on ink whatever its quad holds"""
        aw, ah = 60, 30
        page = bytearray(b"\xff" * aw * ah)
        g = ("&#x2c6;", 0, 0, 10 / judge.S, 10 / judge.S, 39 / judge.S, 19 / judge.S, "CMR10", 10)
        self.assertFalse(judge.accent_on_ink((aw, ah, bytes(page), None), g, 29))
        self.assertTrue(judge.accent_on_ink((aw, ah, bytes(page), None), g, 0))
        for k in range(15):                       # a chevron, two strokes 2 px thick
            for t in range(2):
                page[(18 - k // 2 + t) * aw + 10 + k] = 0
                page[(18 - k // 2 + t) * aw + 39 - k] = 0
        self.assertTrue(judge.accent_on_ink((aw, ah, bytes(page), None), g, 29))

    def test_a_stacked_bar_is_one_glyph(self):
        """the page's \\left|..\\right| is four vextendsingle pieces a side; a reading with CMSY's | pairs one piece
        and the other three are that bar's (bar_pieces_a 6), not unpaired page glyphs; both bars are glyph findings.
        The same reading as the page reads 0"""
        with tempfile.TemporaryDirectory(prefix="test-judge-rects-bar-") as d:
            eq = "\\left| \\frac{\\frac{a}{b}}{\\frac{c}{d}} \\right| = y"
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[10pt]{article}\n\\usepackage{amsmath}\\pagestyle{empty}\n"
                         "\\begin{document}\nText above.\n\\[" + eq + "\\]\nMore text.\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True,
                               check=True).stdout
            bs = sorted((tuple(float(v) for v in m) for m in WORD.findall(x)), key=lambda v: v[1])
            mid = [v for v in bs if v[1] > bs[1][3] + 1 and v[3] < bs[-2][1] - 1]
            b = (min(v[0] for v in mid) - 14, min(v[1] for v in mid) - 4, max(v[2] for v in mid) + 4,
                 max(v[3] for v in mid) + 4)
            tsv = os.path.join(d, "r.tsv")
            with open(tsv, "w") as fh:
                for src, latex in (("same", eq), ("plain", "| \\frac{\\frac{a}{b}}{\\frac{c}{d}} | = y")):
                    fh.write("\t".join([src, "fx", "1", src] + ["%.2f" % v for v in b] + [latex, pdf]) + "\n")
            same, plain = rects.judge_rects(tsv, os.path.join(d, "w"))
            self.assertEqual((same["status"], same["residual"]), ("OK", "0.0000"), same)
            self.assertEqual((plain["unpaired_A"], plain["unpaired_B"]), (0, 0), plain)
            self.assertGreaterEqual(plain["glyph"], 2, plain)
            with open(plain["judge_out"]) as fh:
                self.assertIn("bar_pieces_a 6", fh.read())

    def test_maths_families_full_in_a_group(self):
        """rows that each compile alone but together use more than TeX's 16 maths families: each is set alone,
        none is NOT_COMPILED (eqlists 2002.06055 with MnSymbol and mathpazo: 10 of 181 rows lost before)"""
        shapes = [("cmr", "bx", "n"), ("cmr", "m", "it"), ("cmr", "bx", "it"), ("cmss", "m", "n"), ("cmss", "bx", "n"),
                  ("cmss", "m", "sl"), ("cmtt", "m", "n"), ("cmtt", "m", "it"), ("cmtt", "m", "sl"), ("cmr", "m", "sc"),
                  ("cmr", "m", "sl"), ("cmr", "bx", "sl"), ("cmss", "sbc", "n"), ("cmr", "b", "n")]
        names = ["\\m" + "abcdefghijklmn"[k] for k in range(len(shapes))]
        alpha = " ".join("\\DeclareMathAlphabet{%s}{OT1}{%s}{%s}{%s}" % ((n,) + sh) for n, sh in zip(names, shapes))
        with tempfile.TemporaryDirectory(prefix="test-judge-rects-fam-") as d:
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[10pt]{article}\n\\usepackage{amsmath}\\pagestyle{empty}\n"
                         "\\begin{document}\nText above.\n\\[ x + y = z \\]\nMore text.\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True,
                               check=True).stdout
            bs = sorted((tuple(float(v) for v in m) for m in WORD.findall(x)), key=lambda v: v[1])
            mid = bs[1:-1]
            b = (min(v[0] for v in mid) - 2, min(v[1] for v in mid) - 2, max(v[2] for v in mid) + 2,
                 max(v[3] for v in mid) + 2)
            tsv = os.path.join(d, "r.tsv")
            with open(tsv, "w") as fh:
                for k in range(0, len(names), 2):
                    t = "%s{x} + %s{y} = z" % (names[k], names[k + 1])
                    fh.write("\t".join(["s", "fx", "1", "r%d" % k] + ["%.2f" % v for v in b] + [t, pdf, "", alpha])
                             + "\n")
            out = rects.judge_rects(tsv, os.path.join(d, "w"))
            self.assertEqual([o["status"] for o in out], ["OK"] * len(out), out)

    @unittest.skipUnless(shutil.which("kpsewhich") and subprocess.run(["kpsewhich", "ls1stixscr.fd"],
                         capture_output=True).returncode == 0, "needs the STIX script fonts (ls1stixscr.fd)")
    def test_author_alphabet(self):
        """the author's \\DeclareMathAlphabet line (2103.01507's \\mathstscr): without it the row does not
        compile, with it in the alphabets column it reads 0"""
        alpha = "\\DeclareMathAlphabet{\\mathstscr}{LS1}{stixscr}{m}{n}"
        with tempfile.TemporaryDirectory(prefix="test-judge-rects-alpha-") as d:
            eq = "\\mathstscr{F} + \\mathstscr{L} = x"
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[10pt]{article}\n\\usepackage{amsmath}\\DeclareFontEncoding{LS1}{}{}"
                         "\\DeclareFontSubstitution{LS1}{stix}{m}{n}" + alpha + "\\pagestyle{empty}\n"
                         "\\begin{document}\nText above.\n\\[" + eq + "\\]\nMore text.\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True,
                               check=True).stdout
            bs = sorted((tuple(float(v) for v in m) for m in WORD.findall(x)), key=lambda v: v[1])
            mid = bs[1:-1]
            b = (min(v[0] for v in mid) - 2, min(v[1] for v in mid) - 2, max(v[2] for v in mid) + 2,
                 max(v[3] for v in mid) + 2)
            tsv = os.path.join(d, "r.tsv")
            with open(tsv, "w") as fh:
                for src, al in (("none", ""), ("alpha", alpha)):
                    fh.write("\t".join([src, "fx", "1", src] + ["%.2f" % v for v in b] + [eq, pdf, "", al]) + "\n")
            none, got = rects.judge_rects(tsv, os.path.join(d, "w"))
            self.assertEqual(none["status"], "NOT_COMPILED", none)
            self.assertEqual((got["status"], got["residual"]), ("OK", "0.0000"), got)


class RectsExclude(unittest.TestCase):
    """the exclude cell: a printed equation number named box by box is in no count, and what went is recorded (eqlists
    and the coordinator, 2026-12-12: 17 rectangles whose only findings are the number's glyphs)"""

    def test_cell(self):
        self.assertEqual(rects.exclusions({"exclude": " 1,2,3,4:paired; 5.5,6,7,8 ;"}), [(1, 2, 3, 4), (5.5, 6, 7, 8)])
        self.assertEqual(rects.exclusions({}), [])
        for bad in ("1,2,3", "a,b,c,d", "3,2,1,4", "1,2,3,4:other", "1,2,3,nan", "-1,2,3,4", "(22)"):
            with self.assertRaises(ValueError, msg=bad):
                rects.exclusions({"exclude": bad})

    def test_same_tag(self):
        cs = [(c, float(x)) for x, c in enumerate(("(", "3", ".", "&#x2212;", "a", ")"))]
        for t, want in (("\\tag{3.-a}", True), ("\\tag*{(3.-a)}", True), ("\\tag{\\text{3}.\\mathrm{-a}}", True),
                        ("\\tag{3.-b}", False), ("\\tag*{3.-a}", False), ("\\tag{\\textdagger 3.-a}", False)):
            self.assertEqual(judge.same_tag(judge.TAG.search("x " + t), cs[::-1]), want, t)

    @unittest.skipUnless(all(map(shutil.which, TOOLS)) and os.path.exists(judge.INKCMP), "needs pdflatex, mutool, poppler, inkcmp")
    def test_a_printed_number(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-rects-excl-", dir=os.environ.get("TMPDIR")) as d:
            eq = "a + b = c_{1}"
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[10pt]{article}\n\\usepackage{amsmath}\\pagestyle{empty}\n\\begin{document}\n"
                         "Text above.\n\\[" + eq + "\\tag{22}\\]\nMore text.\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            cs = judge.chars(pdf, 1, 1)[0]
            y = next(c for c in cs if c[0] == "=")[2]
            row = [c for c in cs if abs(c[2] - y) < 4]
            b = (min(c[3] for c in row) - 2, min(c[4] for c in row) - 2, max(c[5] for c in row) + 2, max(c[6] for c in row) + 2)
            self.assertEqual("".join(c[0] for c in row), "a+b=c1(22)")
            cell = lambda gs: ";".join("%.2f,%.2f,%.2f,%.2f" % tuple(c[3:7]) for c in gs)
            number, letter = cell(row[-4:]), cell(row[:1])
            tsv = os.path.join(d, "r.tsv")
            rows = (("none", eq, ""), ("cut", eq, number), ("paired", eq, number.replace(";", ":paired;")),
                    ("same", eq + "\\tag{22}", number), ("other", eq + "\\tag{23}", number), ("part", eq, cell(row[-4:-1])),
                    ("wrong", eq.replace("b", "d"), number), ("letter", eq, number + ";" + letter), ("bad", eq, "(22)"),
                    ("empty", eq, number + ";1,1,2,2"))
            with open(tsv, "w") as fh:
                for n, t, x in rows:
                    fh.write("\t".join([n, "fx", "1", n] + ["%.2f" % v for v in b] + [t, pdf, "", "", "", "", x]) + "\n")
            got = {o["obj_id"]: o for o in rects.judge_rects(tsv, os.path.join(d, "w"))}
            with open(os.path.join(d, "w", "rects.out.tsv")) as fh:
                head = fh.readline().rstrip("\n").split("\t")
                self.assertEqual(fh.readline().rstrip("\n").split("\t")[head.index("excluded")], "")
            with open(got["cut"]["judge_out"]) as fh:
                marks = fh.read()
        f = lambda n: (got[n]["status"], got[n]["residual"], got[n]["unpaired_A"], got[n]["unpaired_B"], got[n]["a_glyphs"])
        self.assertEqual(f("none"), ("OK", "0.4000", 4, 0, 10))
        for n in ("cut", "paired", "same", "empty"):
            self.assertEqual(f(n), ("OK", "0.0000", 0, 0, 6), n)
        self.assertTrue(got["cut"]["excluded"].startswith("4 of 4 ") and got["cut"]["excluded"].count(";") == 3, got["cut"])
        self.assertNotIn("\\tag", got["cut"]["excluded"])
        self.assertTrue(got["same"]["excluded"].endswith(" \\tag{22}"), got["same"])
        self.assertTrue(got["empty"]["excluded"].startswith("4 of 5 "), got["empty"])    # a box that held nothing shows
        self.assertEqual(sum(ln.startswith("X L0 A ") for ln in marks.splitlines()), 4)
        # what no box names, or what the reading says otherwise, is still counted
        self.assertEqual(f("other"), ("OK", "0.6667", 0, 4, 6))
        self.assertEqual(f("part")[2:], (1, 0, 7))
        self.assertGreater(float(got["wrong"]["residual"]), 0)
        self.assertEqual(f("letter")[3:], (1, 5))
        self.assertTrue(got["letter"]["excluded"].startswith("5 of 5 "))
        self.assertEqual((got["bad"]["status"], got["bad"]["excluded"]), ("ERROR", ""))

    @unittest.skipUnless(all(map(shutil.which, TOOLS)) and os.path.exists(judge.INKCMP), "needs pdflatex, mutool, poppler, inkcmp")
    def test_a_number_between_two_rows_is_no_row(self):
        """the number stands at the middle of a two-row display, on a baseline of its own: with it left out the rows
        still take the page's pitch (`page_geometry`), not TeX's"""
        with tempfile.TemporaryDirectory(prefix="test-judge-rects-excl2-", dir=os.environ.get("TMPDIR")) as d:
            eq = "\\begin{aligned} a + b &= c_{1} + x \\\\%s d + e &= f_{2} - y \\end{aligned}"
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[10pt]{article}\n\\usepackage{amsmath}\\pagestyle{empty}\n\\begin{document}\n"
                         "Text above.\n\\[" + eq % "[14pt]" + "\\tag{22}\\]\nMore text.\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            cs = judge.chars(pdf, 1, 1)[0]
            ys = [c[2] for c in cs if c[0] == "="]
            row = [c for c in cs if ys[0] - 4 < c[2] < ys[1] + 4]
            number = [c for c in row if ys[0] + 4 < c[2] < ys[1] - 4]
            self.assertEqual("".join(c[0] for c in number), "(22)")
            b = (min(c[3] for c in row) - 2, min(c[4] for c in row) - 2, max(c[5] for c in row) + 2, max(c[6] for c in row) + 2)
            with open(os.path.join(d, "r.tsv"), "w") as fh:
                fh.write("\t".join(["s", "fx", "1", "o"] + ["%.2f" % v for v in b] + [eq % "", pdf, "", "", "", "", ";".join(
                    "%.2f,%.2f,%.2f,%.2f" % tuple(c[3:7]) for c in number)]) + "\n")
            keep, seen = judge.page_geometry, []
            with mock.patch.object(judge, "page_geometry", lambda *a: seen.append(keep(*a)) or seen[-1]):
                got, = rects.judge_rects(os.path.join(d, "r.tsv"), os.path.join(d, "w"))
        self.assertEqual((got["status"], got["residual"]), ("OK", "0.0000"), got)
        self.assertTrue(seen and all("\\inkpitch" in t for t in seen), seen)


class RectsMacros(unittest.TestCase):
    """the optional thirteenth column: the author's macro definitions, after packages and alphabets, in
    \\makeatletter; a comment or a command that reads, writes or loads is refused for its row only"""

    def test_the_cell(self):
        mac = "\\DeclareMathOperator\\Ln{Ln} \\newcommand{\\<}{\\langle}"
        self.assertEqual(rects.packages({"packages": "bm", "macros": mac}),
                         "\\usepackage{bm}\\makeatletter " + mac + "\\makeatother ")
        self.assertEqual(rects.packages({"macros": "  "}), "")
        self.assertEqual(rects.packages({"macros": "\\def\\pct{50\\%}"}),
                         "\\makeatletter \\def\\pct{50\\%}\\makeatother ", "an escaped % is kept")
        for bad in ("\\def\\a{1} % note", "\\def\\a{1}\\\\% note", "\\immediate\\write18{ls}", "\\input{x}",
                    "\\openout3=x", "\\usepackage{times}", "\\RequirePackage{x}", "\\begin{document}"):
            with self.assertRaises(ValueError, msg=bad):
                rects.packages({"macros": bad})
        for good in ("\\def\\inputs{x}", "\\newcommand\\reader{r}", "\\def\\a{\\%}"):
            rects.packages({"macros": good})                       # a longer name is not the refused command

    def test_a_maths_skip_in_mu_is_assigned_not_setlength(self):
        """eqlists e2e29c5 writes the author's layout settings as \\setlength; calc's \\setlength (loaded by physics,
        mathtools) refuses mu, so a muskip is set by assignment, in either spelling, with its plus and minus.
        Lengths in pt and \\arraystretch are left as written"""
        mac = ("\\renewcommand{\\arraystretch}{1.33}\\setlength{\\thinmuskip}{3mu}"
               "\\setlength\\medmuskip{4mu plus 2mu minus 4mu}\\setlength{\\thickmuskip}{5mu}"
               "\\setlength{\\arraycolsep}{3pt}")
        got = rects.packages({"macros": mac})
        self.assertNotIn("muskip}", got)
        for want in ("\\thinmuskip=3mu\\relax ", "\\medmuskip=4mu plus 2mu minus 4mu\\relax ",
                     "\\thickmuskip=5mu\\relax ", "\\renewcommand{\\arraystretch}{1.33}",
                     "\\setlength{\\arraycolsep}{3pt}"):
            self.assertIn(want, got)

    @unittest.skipUnless(shutil.which("pdflatex"), "needs pdflatex")
    def test_the_assigned_skips_compile_where_calc_is_loaded(self):
        """the rewritten cell compiles beside calc, and sets the skip; the \\setlength cell does not compile"""
        mac = "\\setlength{\\thinmuskip}{3mu}\\setlength{\\medmuskip}{4mu plus 2mu minus 4mu}"
        with tempfile.TemporaryDirectory(prefix="test-judge-rects-mu-", dir=os.environ.get("TMPDIR")) as d:
            for name, pre in (("raw", "\\makeatletter " + mac + "\\makeatother "), ("ours", rects.packages({"macros": mac}))):
                with open(os.path.join(d, name + ".tex"), "w") as fh:
                    fh.write("\\documentclass{article}\\usepackage{calc}" + pre +
                             "\\begin{document}\\typeout{MU=\\the\\medmuskip}$a+b$\\end{document}\n")
                r = subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", name + ".tex"],
                                   cwd=d, capture_output=True, text=True)
                if name == "raw":
                    self.assertNotEqual(r.returncode, 0, "calc refuses mu")
                else:
                    self.assertEqual(r.returncode, 0, r.stdout[-800:])
                    self.assertIn("MU=4.0mu plus 2.0mu minus 4.0mu", r.stdout)

    def test_euscript_and_scalerel(self):
        self.assertEqual(rects.packages({"packages": "euscript,scalerel"}),
                         "\\usepackage{euscript}\\usepackage{scalerel}")

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and os.path.exists(judge.INKCMP),
                         "needs " + ", ".join(TOOLS) + " and build/inkcmp")
    def test_author_macros(self):
        """an operator and a macro of the author's: without the cell the row does not compile, with it it reads 0"""
        # eqlists' form (d2f7aa0): each definition after \\let\\X\\relax, so a name the preamble has (\\< is LaTeX's)
        # cannot fail
        mac = "\\let\\Ln\\relax \\DeclareMathOperator\\Ln{Ln} \\let\\<\\relax \\newcommand{\\<}{\\langle}" \
              " \\def\\@pair#1{(#1)} \\let\\pair\\relax \\newcommand\\pair{\\@pair}"
        with tempfile.TemporaryDirectory(prefix="test-judge-rects-mac-") as d:
            eq = "\\Ln \\< x \\rangle + \\pair{y} = z"
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[10pt]{article}\n\\usepackage{amsmath}\\makeatletter " + mac +
                         "\\makeatother\\pagestyle{empty}\n\\begin{document}\nText above.\n\\[" + eq +
                         "\\]\nMore text.\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True,
                               check=True).stdout
            bs = sorted((tuple(float(v) for v in m) for m in WORD.findall(x)), key=lambda v: v[1])
            mid = bs[1:-1]
            b = (min(v[0] for v in mid) - 2, min(v[1] for v in mid) - 2, max(v[2] for v in mid) + 2,
                 max(v[3] for v in mid) + 2)
            tsv = os.path.join(d, "r.tsv")
            with open(tsv, "w") as fh:
                for src, m in (("none", ""), ("macros", mac)):
                    fh.write("\t".join([src, "fx", "1", src] + ["%.2f" % v for v in b] + [eq, pdf, "", "", m]) + "\n")
            none, got = rects.judge_rects(tsv, os.path.join(d, "w"))
            self.assertEqual(none["status"], "NOT_COMPILED", none)
            self.assertEqual((got["status"], got["residual"]), ("OK", "0.0000"), got)


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and os.path.exists(judge.INKCMP),
                     "needs " + ", ".join(TOOLS) + " and build/inkcmp")
class RectsClass(unittest.TestCase):
    """the author's class: amsart's \\lineskiplimit=1pt spaces a \\tiny align* of \\left( rows 12.79 bp apart where
    article's 0pt gives 12.29 (2409.02789v2 p6, 44 subscripts flagged). A class TeX Live lacks, or one that loads
    fonts (acmart), is set in article; class_used says which"""

    #: the author's first six rows (2409.02789v2 p6, its b_6 and b_5): \\left( rows and scripted rows, whose gaps
    #: fall within 1 pt, where \\lineskiplimit acts
    ROWS = 'b_6 = {} & \\left(a_{11} a_{22} - a_{12} a_{21}\\right) \\left(a_{11} a_{23} - a_{13} a_{21}\\right) \\left(a_{11} a_{32} - a_{12} a_{31}\\right) \\left(a_{11} a_{33} - a_{13} a_{31}\\right) \\\\ & \\cdot \\left(a_{11} a_{22} a_{33} - a_{11} a_{23} a_{32} - a_{12} a_{21} a_{33} + a_{12} a_{23} a_{31} + a_{13} a_{21} a_{32} - a_{13} a_{22} a_{31}\\right) \\\\ b_5 = {} & {-}6 a_{11}^5 a_{22}^2 a_{23}^{\\vphantom{1}} a_{32}^{\\vphantom{1}} a_{33}^2 + 6 a_{11}^5 a_{22}^{\\vphantom{1}} a_{23}^2 a_{32}^2 a_{33}^{\\vphantom{1}} + 8 a_{11}^4 a_{12}^{\\vphantom{1}} a_{21}^{\\vphantom{1}} a_{22}^{\\vphantom{1}} a_{23}^{\\vphantom{1}} a_{32}^{\\vphantom{1}} a_{33}^2 \\\\ & - 5 a_{11}^4 a_{12}^{\\vphantom{1}} a_{21}^{\\vphantom{1}} a_{23}^2 a_{32}^2 a_{33}^{\\vphantom{1}} + 5 a_{11}^4 a_{12}^{\\vphantom{1}} a_{22}^2 a_{23}^{\\vphantom{1}} a_{31}^{\\vphantom{1}} a_{33}^2 - 8 a_{11}^4 a_{12}^{\\vphantom{1}} a_{22}^{\\vphantom{1}} a_{23}^2 a_{31}^{\\vphantom{1}} a_{32}^{\\vphantom{1}} a_{33}^{\\vphantom{1}} \\\\ & + 5 a_{11}^4 a_{13}^{\\vphantom{1}} a_{21}^{\\vphantom{1}} a_{22}^2 a_{32}^{\\vphantom{1}} a_{33}^2 - 8 a_{11}^4 a_{13}^{\\vphantom{1}} a_{21}^{\\vphantom{1}} a_{22}^{\\vphantom{1}} a_{23}^{\\vphantom{1}} a_{32}^2 a_{33}^{\\vphantom{1}} + 8 a_{11}^4 a_{13}^{\\vphantom{1}} a_{22}^2 a_{23}^{\\vphantom{1}} a_{31}^{\\vphantom{1}} a_{32}^{\\vphantom{1}} a_{33}^{\\vphantom{1}} \\\\ & - 5 a_{11}^4 a_{13}^{\\vphantom{1}} a_{22}^{\\vphantom{1}} a_{23}^2 a_{31}^{\\vphantom{1}} a_{32}^2 - 2 a_{11}^3 a_{12}^2 a_{21}^2 a_{23}^{\\vphantom{1}} a_{32}^{\\vphantom{1}} a_{33}^2 - 6 a_{11}^3 a_{12}^2 a_{21}^{\\vphantom{1}} a_{22}^{\\vphantom{1}} a_{23}^{\\vphantom{1}} a_{31}^{\\vphantom{1}} a_{33}^2'

    def test_the_class_sets_the_rows(self):
        # alignedat: rows the judge leaves at the class's pitch; an aligned's take the page's (`page_geometry`)
        eq = "\\begin{alignedat}{1}" + self.ROWS + "\\end{alignedat}"
        with tempfile.TemporaryDirectory(prefix="test-judge-rects-cls-", dir=os.environ.get("TMPDIR")) as d:
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass{amsart}\n\\usepackage{amsmath}\\pagestyle{empty}\n\\begin{document}\n"
                         "{\\tiny\\begin{align*}" + eq.replace("\\begin{alignedat}{1}", "").replace(
                             "\\end{alignedat}", "") + "\\end{align*}}\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True,
                               check=True).stdout
            bs = [tuple(float(v) for v in m) for m in WORD.findall(x)]          # the display alone on its page,
            bs = [v for v in bs if v[3] < 650]                                  # not amsart's first-page folio
            b = (min(v[0] for v in bs) - 2, min(v[1] for v in bs) - 2, max(v[2] for v in bs) + 2,
                 max(v[3] for v in bs) + 2)
            tsv = os.path.join(d, "r.tsv")
            with open(tsv, "w") as fh:
                for src, c in (("amsart", "amsart"), ("none", ""), ("missing", "[11pt]{nosuchclass}"),
                               ("acmart", "[sigconf]{acmart}")):
                    fh.write("\t".join([src, "fx", "1", src] + ["%.2f" % v for v in b] + [eq, pdf, "", "", "", c])
                             + "\n")
            got = {o["obj_id"]: o for o in rects.judge_rects(tsv, os.path.join(d, "w"))}
            with open(os.path.join(d, "w", "rects.out.tsv")) as fh:
                self.assertIn("class_used", fh.readline().rstrip("\n").split("\t"))
            pitch = {}                                   # the reading's row pitch, in each group's own PDF
            for g in glob.glob(os.path.join(d, "w", "batch", "group-*", "lines.tex")):
                with open(g) as fh:
                    cls = "amsart" if "class=amsart" in fh.read() else "article"
                ys = collections.Counter()
                st = subprocess.run(["mutool", "draw", "-F", "stext", "-o", "-", g[:-3] + "pdf"], capture_output=True,
                                    text=True).stdout
                font = ""
                for m in re.finditer(r'<font name="([^"]*)"|<char c="[^"]*" quad="[^"]+" x="[^"]+" y="([^"]+)"', st):
                    if m[1]:
                        font = m[1]
                    elif font.endswith("CMMI6"):
                        ys[round(float(m[2]), 2)] += 1
                rows = sorted(y for y, n in ys.items() if n >= 3)
                pitch[cls] = collections.Counter(round(b - a, 2) for a, b in zip(rows, rows[1:])).most_common(1)[0][0]
        self.assertAlmostEqual(pitch["amsart"], 12.79, delta=0.02)
        self.assertAlmostEqual(pitch["article"], 12.29, delta=0.02)
        self.assertEqual((got["amsart"]["residual"], got["amsart"]["class_used"]), ("0.0000", "amsart"), got["amsart"])
        self.assertEqual(got["none"]["class_used"], "article")
        for k in ("missing", "acmart"):
            self.assertEqual(got[k]["class_used"], "article", k)

    def test_the_cell(self):
        self.assertEqual(rects.doc_class({"class": "amsart"}), "%class []{amsart}\n")
        self.assertEqual(rects.doc_class({"class": "[11pt,reqno]{amsart}"}), "%class [11pt,reqno]{amsart}\n")
        self.assertEqual(judge.doc_class(rects.doc_class({"class": "[11pt,reqno]{amsart}"})), "class=amsart,11pt,reqno,")
        self.assertEqual(judge.doc_class(rects.doc_class({"class": "amsart"})), "class=amsart,")
        self.assertEqual(rects.doc_class({"class": "[11pt, reqno, a4paper]{amsart}"}),
                         "%class [11pt,reqno,a4paper]{amsart}\n")
        self.assertEqual(rects.doc_class({"class": "[sigconf]{acmart}"}), "", "loads fonts")
        self.assertEqual(rects.doc_class({"class": ""}), "")
        # a cell it cannot read is article, never a failed row (1411.5002: "[1p,sort&compress]{elsarticle}")
        for bad in ("{amsart}\\input{x}", "[11pt, re qno]{amsart}", "[1p,sort&compress]{elsarticle}",
                    "[x&y]{amsart}"):
            self.assertEqual(rects.doc_class({"class": bad}), "", bad)
        self.assertEqual(rects.class_used(rects.packages({"class": "[1p,sort&compress]{elsarticle}"})), "article")
        self.assertTrue(rects.packages({"class": "amsart", "macros": "\\def\\x{1}"}).startswith("%class []{amsart}\n"))


class JudgeScriptPlace(unittest.TestCase):
    """T-0158 J1 (arxiv.1710.04811): a script set on the wrong side of its base is a finding, though its ink is the
    page's. Each pair is compared lying on its own origin, so before `placed` the reading's \\bigr)_{2} for the page's
    \\right)^2 scored residual 0, and \\sin_2 for \\sin^2 too."""

    g = staticmethod(lambda c, x, y, size=10.0: (c, x, y, x, y - 5, x + 4, y, "F", size))

    def test_placed_blames_the_moved_glyph_only(self):
        g = self.g
        a = [g("x", 0, 10), g("2", 5, 6, 7.0), g("+", 10, 10), g("y", 15, 10)]
        b = [g("x", 0, 20), g("2", 5, 22, 7.0), g("+", 10, 20), g("y", 15, 20)]      # the 2 set 6 pt too low
        pl = judge.placed(list(zip(a, b)))
        self.assertGreater(abs(pl[1]), judge.PLACE)
        self.assertEqual([round(v, 6) for v in (pl[0], pl[2], pl[3])], [0, 0, 0])
        # a sum whose limits moved is not itself misplaced: the line says where it belongs
        a = [g("a", 0, 10), g("=", 5, 10), g("S", 10, 10), g("m", 10, 4, 7.0), g("i", 11, 15, 7.0), g("b", 20, 10)]
        b = [g("a", 0, 10), g("=", 5, 10), g("S", 10, 10), g("m", 13, 8, 7.0), g("i", 13, 11, 7.0), g("b", 20, 10)]
        pl = judge.placed(list(zip(a, b)))
        self.assertLess(abs(pl[2]), judge.PLACE, pl)
        self.assertGreater(min(abs(pl[3]), abs(pl[4])), judge.PLACE, pl)
        self.assertEqual(judge.placed(list(zip(a[:2], b[:2]))), [0.0, 0.0])

    def test_a_block_on_another_row_is_misplaced(self):
        g = self.g
        # two rows 20 pt apart; the reading set the first row's left side (u..z) on the second, x unchanged. The x
        # order pairs each with itself there, its nearest pairs moved with it: `placed` reads 0 (31c709b plants)
        lhs = [g(c, 5 * n, 10) for n, c in enumerate("uvwxyz")]
        rest = [g(c, 45 + 5 * n, y) for y in (10, 30) for n, c in enumerate("=a+b")]   # most of the line kept its place
        a = lhs + rest
        b = [g(c, x, y + 27) for c, x, y, *_ in lhs] + [g(c, x, y + 7) for c, x, y, *_ in rest]   # set 7 pt lower
        pairs = list(zip(a, b))
        pl = judge.placed(pairs)
        self.assertTrue(all(abs(v) <= judge.PLACE for v in pl), pl)
        rp = judge.row_placed(pairs, a, b, pl)
        self.assertEqual([round(v, 6) for v in rp[:6]], [-2.0] * 6, "a row, 20 pt, of a 10 pt glyph: against its row")
        self.assertEqual(rp[6:], pl[6:])
        # a right reading's rows keep their pairs, and a line the two sides cut into other bands is left as it was
        right = list(zip(a, [g(c, x, y) for c, x, y, *_ in a]))
        self.assertEqual(judge.row_placed(right, a, a, [0.0] * 14), [0.0] * 14)
        one = [g(c, x, 20) for c, x, y, *_ in a]
        self.assertEqual(judge.row_placed(list(zip(a, one)), a, one, pl), pl)

    def test_twins_take_their_own_partners(self):
        g = self.g
        # a fraction's numerator and denominator l at one x, paired crosswise by the x sort (1805.01788 p3 L19)
        a = [g("a", 0, 10), g("l", 5, 4), g("l", 5, 16), g("b", 10, 10)]
        b = [g("a", 0, 30), g("l", 5, 36), g("l", 5, 24), g("b", 10, 30)]
        pairs, ua, ub = judge.twins(list(zip(a, b)), [], [])
        self.assertEqual([(p[0][2], p[1][2]) for p in pairs], [(10, 30), (4, 24), (16, 36), (10, 30)])
        self.assertEqual((ua, ub), ([], []))
        # a page glyph of the row above took the rendered u; its own page u was left unpaired (lib:4859edad9294
        # p1287 L25, "number")
        a = [g("n", 72, 687.4), g("u", 78.2, 673.0), g("m", 84.7, 687.4)]
        b = [g("n", 2, 12.8), g("u", 8.2, 12.8), g("m", 14.7, 12.8)]
        pairs, ua, ub = judge.twins(list(zip(a, b)), [g("u", 78.2, 687.4)], [])
        self.assertEqual([p[0][2] for p in pairs], [687.4, 687.4, 687.4])
        self.assertEqual([c[2] for c in ua], [673.0])
        self.assertEqual(judge.placed(pairs), [0.0, 0.0, 0.0])
        # a character never loses a pair to the column rule: \\cdots 4.4 pt apart, whose offset differs from the
        # line's by 4.3 pt, slid one dot along and left the last without a partner in its column (board
        # lib:5a5c76391c9c p4 MathPix: unpaired 2 more on each side, glyphs counted twice)
        a = [g(c, 300 + 20 * n, 519.26) for n, c in enumerate("rstuvwx")] + \
            [g("&#xb7;", 452.47, 519.26), g("&#xb7;", 456.9, 519.26), g("&#xb7;", 461.33, 519.26)]
        b = [g(c, 166.61 + 20 * n, 10.37) for n, c in enumerate("rstuvwx")] + \
            [g("&#xb7;", 314.81, 10.37), g("&#xb7;", 319.24, 10.37), g("&#xb7;", 323.66, 10.37)]
        pairs, ua, ub = judge.twins(list(zip(a, b)), [], [])
        self.assertEqual(pairs, list(zip(a, b)))
        self.assertEqual((ua, ub), ([], []))
        # along a misread line the offset drifts: an unpaired page twin where the drift points is in another column,
        # and does not take the rendered glyph (board 0864 p4 Gemma4 L45: v, a, e taken from their own words)
        a = [g(c, 20 * n, 10) for n, c in enumerate("rstuw")] + [g("v", 100, 10)]
        b = [g(c, 20 * n, 10) for n, c in enumerate("rstuw")] + [g("v", 125, 10)]
        pairs, ua, ub = judge.twins(list(zip(a, b)), [g("v", 124, 10)], [])
        self.assertEqual(pairs, list(zip(a, b)))
        # two equal glyphs side by side keep their order: `))` is 3.5 pt apart, the line has drifted by 6 pt, and
        # y is 0.02 pt off in one of them (held-out lib:8ca48a6a4709 p130, MathPix L26: both steps false)
        a = [g("a", 0, 10), g("b", 10, 10), g("c", 20, 10), g(")", 40, 10.02), g(")", 43.5, 10)]
        b = [g("a", 0, 30), g("b", 10, 30), g("c", 20, 30), g(")", 46, 30), g(")", 49.5, 30.02)]
        pairs, ua, ub = judge.twins(list(zip(a, b)), [], [])
        self.assertEqual(pairs, list(zip(a, b)))
        # but a row over a row still trades, each row in its own order
        a = [g("a", 0, 10), g("l", 5, 4), g("l", 9, 4), g("l", 5, 16), g("l", 9, 16), g("b", 20, 10)]
        b = [g("a", 0, 30), g("l", 5, 36), g("l", 9, 36), g("l", 5, 24), g("l", 9, 24), g("b", 20, 30)]
        pairs, ua, ub = judge.twins(list(zip(a, b)), [], [])
        self.assertEqual([(q[1] - p[1], q[2] - p[2]) for p, q in pairs], [(0, 20)] * 6)
        # pairs that are already right are left alone
        a = [g("l", 5, 4), g("l", 5, 16), g("b", 10, 10)]
        b = [g("l", 5, 4), g("l", 5, 16), g("b", 10, 10)]
        self.assertEqual(judge.twins(list(zip(a, b)), [], [])[0], list(zip(a, b)))

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_script_on_the_wrong_side_is_a_finding(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-place-") as d:
            eq = "\\left(S_R^2\\right)^2\\left(S_L^2 S_R^2+\\sin^2\\theta_H\\right)^2=0"
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[12pt]{article}\n\\usepackage{amsmath}\\pagestyle{empty}\n\\begin{document}\n"
                         "Text.\n\\[" + eq + "\\]\nMore.\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True,
                               check=True).stdout
            bs = [tuple(float(v) for v in m) for m in WORD.findall(x)]
            bs.sort(key=lambda v: v[1])                          # Text., the display in pieces, More.
            mid = bs[1:-1]
            self.assertEqual(len(mid), 5, bs)
            b = (min(v[0] for v in mid) - 2, min(v[1] for v in mid) - 1, max(v[2] for v in mid) + 2,
                 max(v[3] for v in mid) + 1)
            readings = {"own": eq,
                        "sub": "\\bigl(S_{R}^{2} \\bigr)_{2} \\bigl(S_{L}^{2} S_{R}^{2} + \\sin^{2} \\theta_{H} \\bigr)_{2} = 0",
                        "sin": eq.replace("\\sin^2", "\\sin_2")}
            tsv = os.path.join(d, "r.tsv")
            with open(tsv, "w") as fh:
                for k, t in readings.items():
                    fh.write("\t".join([k, "fx", "1", k] + ["%.2f" % v for v in b] + [t, pdf]) + "\n")
            own, sub, sin = rects.judge_rects(tsv, os.path.join(d, "w"))
            for r in (own, sub, sin):
                self.assertEqual(r["status"], "OK", r)
            got = {}
            for r in (own, sub, sin):
                with open(r["judge_out"]) as fh:
                    got[r["obj_id"]] = [ln.split() for ln in fh if ln.startswith("G ")]
            moved = lambda k: [f[2] for f in got[k] if abs(float(f[16])) > judge.PLACE]
            self.assertEqual(moved("own"), [])
            self.assertEqual(moved("sub"), ["2", "2"])                  # the two outer exponents
            self.assertEqual(moved("sin"), ["2"])
            self.assertTrue(all(f[8] == "1" for k in ("sub", "sin") for f in got[k] if abs(float(f[16])) > judge.PLACE))
            self.assertGreater(float(sub["residual"]), float(own["residual"]) + 0.05, (own, sub))
            self.assertGreater(float(sin["residual"]), float(own["residual"]) + 0.02, (own, sin))


    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_twins_on_a_page(self):
        """the page's denominator l lies right of its numerator l, the reading's left of it: the x sort pairs them
        crosswise, and only `twins` gives each its own partner (else both read misplaced)"""
        with tempfile.TemporaryDirectory(prefix="test-judge-twins-") as d:
            _accent_case(d, "t", "We have $a = \\frac{l}{\\,l} + b$ here.", "We have \\(a = \\frac{\\,l}{l} + b\\) here.")
            out = io.StringIO()
            res = judge.judge(os.path.join(d, "t", "page.pdf"), 1, os.path.join(d, "t", "r.lines.json"),
                              os.path.join(d, "t", "g"), out=out, route="glyph", setter=False)
            ls = [ln.split() for ln in out.getvalue().splitlines() if ln.startswith("G ") and ln.split()[2] == "l"]
            self.assertEqual(len(ls), 2, out.getvalue())
            self.assertEqual([f[16] for f in ls], ["0.000", "0.000"], ls)
            self.assertEqual(res["misplaced"], 0)


FIXTURE_T3_DVIPS = os.path.join(os.path.dirname(__file__), "fixtures", "type3-dvips-bitmap.pdf")


class JudgeNamelessType3(unittest.TestCase):
    """T-0158 J2 and its remainder (2026-11-25): dvips + Ghostscript bitmap fonts are Type 3 with no name (mutool: "Type3 (21 0 R)"). Counted as an
    unmapped family they made a CM page FONT_UNMAPPED: arxiv.0910.1368 p12, 870 body-text glyphs in "Type3 (106 0 R)",
    its 6 T-0158 rectangles NO_TEXT. The fixture is that case made small: `latex` (12pt article) of two lines, "Some
    text set from bitmaps, \\textbf{bold words}, and $x+y$ in maths." and "A second line all in the bitmap text
    font.", `dvips -Ppk -u nocmr12.map` (pdftex.map without its cmr12 line, so cmr12 comes as a PK bitmap), `ps2pdf`:
    the text in a nameless Type 3, the bold and the maths named Type 1."""

    @unittest.skipUnless(os.path.exists(judge.INKCMP), "needs build/inkcmp (make)")
    def test_ink_side_is_registered(self):
        """a B side "=k" is reading page k's ink, at the shift given and within 2 px of it: both renderers floor a
        device origin known here only to a fraction of a pixel (0910.1368 p12: 17 of 80 pairs at the shift given)"""
        def pgm(path, dots):
            px = bytearray(b"\xff" * 40 * 40)
            for x, y in dots:
                px[y * 40 + x] = 0
            with open(path, "wb") as fh:
                fh.write(b"P5 40 40 255\n" + bytes(px))
        blob = [(x, y) for x in range(10, 16) for y in range(10, 20) if not (12 <= x <= 13 and 12 <= y <= 16)]
        with tempfile.TemporaryDirectory(prefix="test-judge-pageb-") as d:
            a, b = os.path.join(d, "a.pgm"), os.path.join(d, "b.pgm")
            pgm(a, blob)
            pgm(b, [(x + 1, y + 5) for x, y in blob])               # one px right of the shift given (0, 5)
            ink = lambda dx, dy: judge.glyph_job([], [(None, ("=0", "-", (0.0, 0.0, 0.0, 0.0), dx, dy),
                                                       (5, 5, 25, 25), [])], a, [(0, b)])[0][0]
            self.assertEqual(ink(0, 5)[:3], (0, 0, 0))
            self.assertEqual(ink(1, 5)[:3], (0, 0, 0))
            self.assertGreater(ink(4, 5)[0], 0, "3 px off: not registered")
            pgm(b, [(x + 1, y + 5) for x, y in blob if x != 10])    # one column less: a difference at any shift
            self.assertGreater(ink(0, 5)[0], 0)

    def test_names(self):
        self.assertTrue(judge.TYPE3_NAMELESS.fullmatch("Type3 (106 0 R)"))
        # pdfTeX's own name for a PK bitmap font it embeds (held-out lib:6f8e6028000c p2's text in F28, F31, F32).
        # A CID TrueType "CIDFont+F1" reads F1 in stext too: `nameless` tells them apart by the page's font types
        self.assertTrue(judge.TYPE3_NAMELESS.fullmatch("F32"))
        for n in ("F32-Bold", "DejaVuSerif", "Type3", "CMR10"):
            self.assertFalse(judge.TYPE3_NAMELESS.fullmatch(n), n)

    def test_nameless_type3_sizes_do_not_vote(self):
        g = lambda f, z: ("a", 0, 0, 0, 0, 1, 1, f, z)
        # arxiv.0910.1368 p12's sizes: body text in "Type3 (106 0 R)" at 0.12, digits in CMR10 and maths at 10.9091
        ac = [g("Type3 (106 0 R)", 0.12)] * 5 + [g("CMR10", 10.9091)] * 2 + [g("CMMI10", 10.9091), g("CMEX10", 10.9091)]
        voters, page = judge.size_voters(ac)
        self.assertEqual(voters, [False] * 5 + [True, True, True, False])
        self.assertEqual(page, 10.9091)
        self.assertEqual(judge.size_voters([g("Type3 (1 0 R)", 0.12)]), ([False], 10.0))

    def test_a_cid_truetype_F_n_votes_its_own_size(self):
        """mutool's stext drops the prefix of "CIDFont+F1", a CID TrueType font, so it reads "F1" like pdfTeX's PK
        bitmaps; its sizes are the drawn ones (outside lib:908b2d15d647 p28: figure text at 4.85, 5.38 and 5.85 bp,
        stext = trace trm x CTM, beside CMR8 at 7.97). Not voting, its lines were set at the page's 7.97: ratios 1.64,
        1.48, 1.36 and 695 of 715 glyphs flagged. Where the page's F1 IS Type 3, it still does not vote"""
        g = lambda f, z: ("a", 0, 0, 0, 0, 1, 1, f, z)
        ac = [g("F1", 4.85)] * 6 + [g("F1", 5.38)] * 2 + [g("CMR8", 7.97)] * 3
        voters, page = judge.size_voters(ac, t3=set())
        self.assertEqual(voters, [True] * 11)
        self.assertEqual(judge.vote_size([c[8] for c, v in zip(ac[:8], voters) if v], False, page), 4.85)
        voters, page = judge.size_voters(ac, t3={"F1"})                # pdfTeX's PK bitmap font F1: Type 3
        self.assertEqual((voters, page), ([False] * 8 + [True] * 3, 7.97))
        self.assertEqual(judge.size_voters(ac)[0], [False] * 8 + [True] * 3)       # no list: as before
        self.assertEqual(judge.size_voters([g("Type3 (1 0 R)", 0.12)], t3=set()), ([False], 10.0))   # always nameless
        self.assertEqual(judge.letter_size(ac, 9.0, t3=set()), 4.85)
        self.assertEqual(judge.letter_size(ac, 9.0, t3={"F1"}), 7.97)

    def test_a_line_with_no_size_takes_the_page_size(self):
        self.assertEqual(judge.vote_size([], False, 10.9091), 10.9091)
        self.assertEqual(judge.vote_size([], True), 10.0)
        self.assertEqual(judge.vote_size([9.0, 9.0], False, 10.9091), 9.0)

    def judged(self, pdf: str, readings: dict) -> dict:
        """each reading (two lines) judged against the page; the line boxes from the glyphs' own quads, by baseline:
        pdftotext's lines are taller for Type 3 text (its FontBBox), and the second line's box reached over the first
        line's p"""
        rows = collections.defaultdict(list)
        for c in judge.chars(pdf, 1, 1)[0]:
            rows[round(c[2])].append(c)
        bs = [(min(c[3] for c in r), min(c[4] for c in r), max(c[5] for c in r), max(c[6] for c in r))
              for _, r in sorted(rows.items())]
        self.assertEqual(len(bs), 2, bs)
        w, h = judge.page_size(pdf, 1)
        k = 200 / 72
        got = {}
        with tempfile.TemporaryDirectory(prefix="test-judge-t3d-") as d:
            for name, texts in readings.items():
                doc = {"pages": [{"page": 1, "page_width": round(w * k), "page_height": round(h * k), "lines": [
                    {"type": "text", "text": t, "region": {
                        "top_left_x": int(b[0] * k) - 2, "top_left_y": int(b[1] * k) - 2,
                        "width": int((b[2] - b[0]) * k) + 4, "height": int((b[3] - b[1]) * k) + 4}}
                    for t, b in zip(texts, bs)]}]}
                lj = os.path.join(d, name + ".lines.json")
                with open(lj, "w") as fh:
                    json.dump(doc, fh)
                out = io.StringIO()
                res = judge.judge(pdf, 1, lj, os.path.join(d, name), out=out, route="glyph", setter=False)
                got[name] = (res, out.getvalue().splitlines())
                # METAFONT's bitmaps go to the job's folder, never to the user's texmf-var (house rule: no file
                # outside the project)
                pks = [f for _, _, fs in os.walk(os.path.join(d, name, "pk")) for f in fs if f.endswith("pk")]
                self.assertTrue(pks, "no PK bitmap in the job's folder")
        return got

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_t1_bitmaps_are_set_in_their_own_designs(self):
        """an 11pt T1 page (`latex`, `dvips -Ppk -u noec.map`: pdftex.map without its ec*/tc* lines, `ps2pdf`): its
        body text is ecrm1095.600pk. fix-cm would set ecrm1000 scaled to 10.95 pt, whose bitmaps differ"""
        pdf = os.path.join(os.path.dirname(__file__), "fixtures", "type3-dvips-ec.pdf")
        self.assertEqual(judge.font_preamble(pdf, 1), ("cm", judge.PK_PRE + "\n" + judge.PK_T1))
        self.assertFalse(judge.t1_bitmaps(FIXTURE_T3_DVIPS, ["Type3 (21 0 R)"]), "the OT1 fixture's cmr12")
        first = "A first line of text, {\\fontencoding{OT1}\\selectfont 1234} and \\(x+y\\) in maths."
        second = "The second line is all in the bitmap text font."
        res, lines = self.judged(pdf, {"own": (first, second)})["own"]
        self.assertEqual(lines[-1], "STATUS OK")
        self.assertEqual((res["unpaired_A"], res["unpaired_B"]), (0, 0))
        t3 = [ln.split() for ln in lines if ln.startswith("G ") and "Type3" in ln]
        self.assertGreater(len(t3), 60)
        self.assertEqual([f for f in t3 if f[8] == "1"], [])

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_the_page_is_judged(self):
        self.assertEqual(judge.font_preamble(FIXTURE_T3_DVIPS, 1), ("cm", judge.PK_PRE))   # set in the same bitmaps
        first = "Some text set from bitmaps, \\textbf{bold words}, and \\(x+y\\) in maths."
        second = "A second line all in the bitmap text font."
        got = self.judged(FIXTURE_T3_DVIPS, {"own": (first, second), "one": (first.replace("maths.", "mathe."), second)})
        res, lines = got["own"]
        self.assertEqual(lines[-1], "STATUS OK")
        self.assertEqual((res["unpaired_A"], res["unpaired_B"]), (0, 0))
        g = [ln.split() for ln in lines if ln.startswith("G ")]
        t3 = [f for f in g if "Type3" in " ".join(f)]
        self.assertEqual(len(t3), sum(1 for f in g if f[1] == "L1") + 36, "the bitmap text of both lines is paired")
        # the second line has no named glyph: it is set at the page's 11.955 pt, not at 10
        l1 = [f for f in g if f[1] == "L1"]
        self.assertEqual(len(l1), 34)
        # the reading's text is set in the page's own PK bitmaps (PK_PRE) and compared ink against ink: no clean
        # bitmap glyph flags (against cm-super's outlines 14 of the 70 did, solid up to 41)
        self.assertEqual([f for f in t3 if f[8] == "1"], [])
        self.assertEqual(res["glyph"], 0)
        res1, lines1 = got["one"]
        (plant,) = [ln.split() for ln in lines1 if ln.startswith("G L0 s e ")]
        self.assertEqual(plant[8], "1", plant)
        self.assertEqual(res1["glyph"], 1)


class JudgeMathScript(unittest.TestCase):
    """\\mathscr (mathrsfs) is in the judge's setup: a correct RSFS reading compiled to NOT_COMPILED ("Undefined
    control sequence") before (glyphdrill3-e4, 2026-11-26); board lib:b21e554b9232's PDF sets rsfs10"""

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_mathscr_line_compiles_and_pairs(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-rsfs-") as d:
            res, lines = _accent_case(d, "s", "The space $\\mathscr{L}(X)$ here.", "The space \\(\\mathscr{L}(X)\\) here.",
                                      "\\usepackage{mathrsfs}\n", route="glyph")
            self.assertEqual(res["not_compiled"], 0, lines)
            self.assertEqual([ln for ln in lines if ln.startswith("N ")], [])
            (g,) = [ln.split() for ln in lines if ln.startswith("G L0 L L ")]
            self.assertEqual(g[8], "0", g)                     # RSFS L against RSFS L: equal ink
            self.assertIn("RSFS", g[11].upper())


class JudgePrintedRows(unittest.TestCase):
    """A line of several printed rows pairs row by row (1511.08771 p2709 Table 560: an aligned cell of 4 rows, the
    print's first row packed tight, our setting natural; sorted by x the rows interleaved otherwise on the two sides
    and 77 / 77 glyphs went unpaired, the page's residual 0.6490)"""

    g = staticmethod(lambda c, x, y0, y1: (c, x, y1, x, y0, x + 5, y1, "F", 10.0))

    def test_bands_and_the_guard(self):
        g = self.g
        a = [g("a", 0, 0, 10), g("b", 6, 0, 10), g("c", 0, 20, 30), g("d", 9, 20, 30), g("2", 6, -3, 4)]
        self.assertEqual([[c[0] for c in r] for r in judge.bands(a)], [["a", "2", "b"], ["c", "d"]])
        b = [g("a", 0, 0, 10), g("b", 4, 0, 10), g("c", 0, 20, 30), g("d", 3, 20, 30), g("2", 4, -3, 4)]
        ra, rb = judge.printed_rows(sorted(a, key=lambda c: c[1]), sorted(b, key=lambda c: c[1]))
        self.assertEqual([c[0] for c in ra], ["a", "2", "b", "c", "d"])
        self.assertEqual([c[0] for c in rb], ["a", "2", "b", "c", "d"])
        self.assertIsNone(judge.printed_rows(a[:2], b[:2]), "one row: the x order")
        chained = judge.printed_rows(a, b[:2] + [g("c", 0, 5, 30)])     # a tall c chains the rows: cut at a's (`bands_at`)
        self.assertEqual([c[0] for c in chained[1]], ["a", "b", "c"])
        self.assertIsNone(judge.printed_rows(a, b + [g("e", 0, 40, 50)]), "2 bands against 3: the x order")
        big = [g("x", k, 0, 10) for k in range(10)] + [g("y", 0, 20, 30)]
        self.assertIsNone(judge.printed_rows(big, big[:3] + [g("y", 0, 20, 30)]), "10 against 3 glyphs: not the same row")

    def test_a_lone_bar_is_no_row(self):
        """held-out eqlists lib:ca0ee04488eb p86 L9, a 5-row aligned display: an overbar over a mu (34 px) is 4 px
        tall and does not overlap it in y, so the page read 7 bands against the reading's 5, the row order was not
        offered and 40 glyphs went unpaired; the bar joins its nearest band"""
        g = self.g
        row1 = [g("m", 0, 0, 34), g("u", 8, 0, 34), g("x", 16, 0, 34)]
        row2 = [g("m", 0, 44, 78), g("u", 8, 44, 78), g("x", 16, 44, 78)]
        bar = g("&#xaf;", 0, 38, 42)                 # 2 px over row 2, 4 px under row 1
        self.assertEqual([[c[0] for c in r] for r in judge.bands(row1 + [bar] + row2)],
                         [["m", "u", "x"], ["m", "&#xaf;", "u", "x"]])
        up = g("&#xaf;", 0, 36, 40)                  # 2 px under row 1, 4 px over row 2
        self.assertEqual([len(r) for r in judge.bands(row1 + [up] + row2)], [4, 3], "the nearest band")
        tie = g("&#xaf;", 0, 37, 41)                 # 3 px each way: the band below, which an accent sits on
        self.assertEqual([len(r) for r in judge.bands(row1 + [tie] + row2)], [3, 4], "a tie: the band below")
        self.assertIsNotNone(judge.printed_rows(row1 + [bar] + row2, row1 + row2), "5 rows against 5")
        low = [g(c, x, 64, 98) for c, x in (("m", 0), ("u", 8), ("x", 16))]
        short = g("e", 0, 44, 56)                    # 12 px of 34, over FLAT's 10.2: a row of its own
        self.assertEqual(len(judge.bands(row1 + [short] + low)), 3)
        bars = [g("&#xaf;", 0, 0, 4), g("&#xaf;", 0, 10, 14)]
        self.assertEqual(len(judge.bands(bars)), 2, "bars alone are not flat against themselves")

    def test_row_order_only_where_it_pairs_more(self):
        """board lib:1a36bfe66b9c p154 Gemma4 L3: the page's prime touches the main band, the reading's sits above
        it; in row order the page's phi (U+03D5) and the reading's (U+03C6), equal ink, met a 2-against-1 replace and
        went unpaired. The x order paired them, so it is kept"""
        g = self.g
        a = [g("v", 0, 0, 8), g("S", 0, 10, 30), g("'", 4, 9, 14), g("&#x3d5;", 8, 12, 30), g("b", 12, 12, 30),
             g("d", 0, 32, 40)]
        b = [g("v", 0, 0, 8), g("S", 0, 10, 30), g("'", 4, 2, 6), g("&#x3c6;", 8, 12, 30), g("b", 12, 12, 30),
             g("d", 0, 32, 40)]
        xa, xb = sorted(a, key=lambda c: c[1]), sorted(b, key=lambda c: c[1])
        rows = judge.printed_rows(xa, xb)
        self.assertIsNotNone(rows, "the bands match in number and size")
        self.assertLess(len(judge.sequence_pairs(*rows)[0]), len(judge.sequence_pairs(xa, xb)[0]))
        ca, cb, pairs, ua, ub, by_row = judge.choose_order(xa, xb)
        self.assertEqual(by_row, 0)
        self.assertIn(("&#x3d5;", "&#x3c6;"), [(p[0][0], p[1][0]) for p in pairs])
        # where rows pair more, they are taken
        ca, cb, pairs, ua, ub, by_row = judge.choose_order(*[sorted(v, key=lambda c: c[1]) for v in (
            [g("a", 0, 0, 10), g("b", 6, 0, 10), g("c", 0, 20, 30), g("d", 9, 20, 30)],
            [g("a", 0, 0, 10), g("b", 4, 0, 10), g("c", 0, 20, 30), g("d", 3, 20, 30)])])
        self.assertEqual((by_row, len(pairs)), (1, 4))

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_tight_row_pairs(self):
        page = ("$\\begin{aligned} x &= a\\!+\\!b\\!+\\!c\\!+\\!d\\!+\\!e\\!+\\!f\\!+\\!g\\!+\\!h \\\\ "
                "y &= p+q+r+s+t+u+v+w+z \\end{aligned}$")
        read = ("\\(\\begin{aligned} x &= a+b+c+d+e+f+g+h \\\\ y &= p+q+r+s+t+u+v+w+z \\end{aligned}\\)")
        with tempfile.TemporaryDirectory(prefix="test-judge-rows-") as d:
            res, lines = _accent_case(d, "r", page, read, "\\usepackage{amsmath}\n", route="glyph", typ="math")
            self.assertEqual(res["lines_by_row"], 1, lines)
            self.assertEqual((res["unpaired_A"], res["unpaired_B"]), (0, 0), [ln for ln in lines if ln.startswith("U ")])


class JudgeOT1Quotes(unittest.TestCase):
    """A CM page prints its quotes from OT1 cmr10 (quotedblleft 0.5 em wide); the judge's T1 set them from cm-super's
    SFRM, another design 0.333 em wide, so a reading that wrote the right "\u201c" flagged (board 2103.01507 p118:
    ours' \u201c and \u201d at solid 58 and 9, its last 2 glyph findings)"""

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_curly_quotes_pair_clean(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-quotes-") as d:
            _accent_case(d, "q", "as the ``constant'' and `single' sections here.",
                         "as the \u201cconstant\u201d and \u2018single\u2019 sections here.", route="glyph")
            out = io.StringIO()                          # pdflatex's setting, as on the board page (not the setter)
            res = judge.judge(os.path.join(d, "q", "page.pdf"), 1, os.path.join(d, "q", "r.lines.json"),
                              os.path.join(d, "q", "p"), out=out, route="glyph", setter=False)
            lines = out.getvalue().splitlines()
            self.assertIn("set by pdflatex", lines[0])
            q = [ln.split() for ln in lines if ln.startswith("G ") and ln.split()[2] in
                 ("&#x201c;", "&#x201d;", "&#x2018;", "&#x2019;")]
            self.assertEqual(len(q), 4, lines)
            self.assertEqual([f[8] for f in q], ["0"] * 4, q)


class JudgeFindingKind(unittest.TestCase):
    """J4: each G line's last field is what JUDGE1 counted for the pair, so a reader of the G lines (board_run's
    finding_boxes) counts as the residual does: a flagged pair in a face TeX cannot set (MathTime) is no glyph finding,
    a pair in the wrong place is one in any face"""

    def test_count_returns_the_kind(self):
        res = collections.Counter()
        self.assertEqual(judge.count(res, "a", "b", "-", "-", "CMR10", True, 0.0), "g")
        self.assertEqual(judge.count(res, "a", "a", "-", "b", "CMR10", True, 0.0), "s")
        self.assertEqual(judge.count(res, "[", "[", "-", "-", "YtllkcRjyfrxMTEX", True, 0.0), "-")   # c57a p293
        self.assertEqual(judge.count(res, "2", "2", "-", "-", "YtllkcRjyfrxMTEX", False, 1.4), "g")  # misplaced
        self.assertEqual(judge.count(res, "a", "a", "-", "-", "CMR10", False, 0.0), "-")
        self.assertEqual((res["glyph"], res["style"], res["unmeasurable"], res["glyphs"]), (2, 1, 2, 5))

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_kinds_add_up_to_judge1(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-kind-") as d:
            res, lines = _accent_case(d, "k", "The value $x_2$ and some \\textit{italic} text.",
                                      "The valve \\(x^2\\) and some italic text.", route="glyph")
            g = [ln.split() for ln in lines if ln.startswith("G ")]
            kinds = collections.Counter(f[17] for f in g)
            self.assertEqual((kinds["g"], kinds["s"]), (res["glyph"], res["style"]), g)
            self.assertGreater(kinds["g"], 0)
            self.assertGreater(kinds["s"], 0)


class JudgeFontExpansion(unittest.TestCase):
    """J6: a page set with microtype's font expansion draws a justified line's glyphs up to 2-3 % wider or narrower
    (the glyph matrix's x scale against its y scale), and a page in Latin Modern draws LM's designs; the judge set the
    reading unexpanded, in T1 cm-super. Board lib:c9daf79960c3 p68: 11 of ours' 14 glyph findings were LMRoman12 a's,
    i and b at the right place; with lmodern and the page's expansion, 1 is left"""

    def test_expanded(self):
        e = judge.expanded
        self.assertEqual(e((50.82, 0, 0, -49.81), (49.81, 0, 0, -49.81))[0], 50.82)            # +2 %: taken
        self.assertEqual(e((49.81, 0, 0, -49.81), (60, 0, 0, -60)), (60, 0, 0, -60))           # none, any size
        self.assertAlmostEqual(e((50.82, 0, 0, -49.81), (60, 0, 0, -60))[0], 60 * 50.82 / 49.81)   # the ratio, not the size
        self.assertEqual(e((52, 0, 0, -49.81), (49.81, 0, 0, -49.81)), (49.81, 0, 0, -49.81))  # 4.4 %: not expansion
        self.assertEqual(e((49.81, 3, 0, -49.81), (49.81, 0, 0, -49.81)), (49.81, 0, 0, -49.81))  # slanted: not
        self.assertEqual(e(None, (1, 0, 0, 1)), (1, 0, 0, 1))

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_expanded_lm_line_pairs(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-expansion-") as d:
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[12pt]{article}\\usepackage[T1]{fontenc}\\usepackage{lmodern}"
                         "\\usepackage[expansion=true,stretch=30,shrink=30,step=5]{microtype}\\pagestyle{empty}\n"
                         "\\begin{document}\n\\noindent WWW MMM mmm WWM wmw MWM www mmw WMW MMW www mmm WWW MWM mmw wmw "
                         "MMM WWW mmm WMW mmw www.\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            self.assertEqual(judge.font_preamble(pdf, 1), ("cm", "\\usepackage{lmodern}"))
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout
            L = re.findall(r'<line xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</line>', x, re.S)
            x0, y0, x1, y1, body = L[0]                  # the first line: justified, expanded 3 %
            w, h = judge.page_size(pdf, 1)
            k = 200 / 72
            doc = {"pages": [{"page": 1, "page_width": round(w * k), "page_height": round(h * k), "lines": [
                {"type": "text", "text": " ".join(re.findall(r">([^<]+)</word>", body)), "region": {
                    "top_left_x": int(float(x0) * k) - 2, "top_left_y": int(float(y0) * k) - 2,
                    "width": int((float(x1) - float(x0)) * k) + 4, "height": int((float(y1) - float(y0)) * k) + 4}}]}]}
            lj = os.path.join(d, "r.lines.json")
            with open(lj, "w") as fh:
                json.dump(doc, fh)
            res = judge.judge(pdf, 1, lj, os.path.join(d, "w"), out=io.StringIO(), route="glyph", setter=False)
            self.assertGreater(res["glyphs"], 30)
            self.assertEqual(res["glyph"], 0)                    # 23 unexpanded


class JudgeFrames(unittest.TestCase):
    """J5: a closed frame (\\boxed, \\fbox) is one connected rectangle that rule_like drops whole; it is taken as its
    top and bottom edges on both sides (judge.frame_edges, inkcmp rules). c57a p293's (13.9), a faithful \\boxed
    reading: 2 rules missing -> 0"""

    def test_frame_edges(self):
        frame = [(0, 0, 99)] + [(y, 0, 1) for y in range(1, 39)] + [(y, 98, 99) for y in range(1, 39)] + [(39, 0, 99)]
        self.assertEqual(judge.frame_edges((0, 0, 99, 39), frame), [(0, 0), (39, 39)])
        sigma = [(0, 0, 99)] + [(y, y, y + 3) for y in range(1, 39)] + [(39, 0, 99)]      # top and bottom bars, no sides
        self.assertEqual(judge.frame_edges((0, 0, 99, 39), sigma), [])
        self.assertEqual(judge.frame_edges((0, 0, 99, 9), frame[:1] + [(y, 0, 1) for y in range(1, 9)] + [(9, 0, 99)]), [])
        small = [(0, 0, 15)] + [(y, 0, 1) for y in range(1, 15)] + [(y, 14, 15) for y in range(1, 15)] + [(15, 0, 15)]
        self.assertEqual(judge.frame_edges((0, 0, 15, 15), small), [], "a glyph's remnant (5a5c p4: 16 px), not a frame")

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_boxed_formula_pairs_its_frame(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-boxed-") as d:
            res, lines = _accent_case(d, "b", "The law $\\boxed{a+b=c}$ holds.", "The law \\(\\boxed{a+b=c}\\) holds.",
                                      "\\usepackage{amsmath}\n", route="glyph", typ="math")
            self.assertGreaterEqual(res["rules_a"], 2, lines)                # the frame's top and bottom
            self.assertEqual((res["rules_missing"], res["rules_invented"]), (0, 0), [l for l in lines if l.startswith("R ")])


class JudgeLigatureBreaks(unittest.TestCase):
    """J7: a page that draws an f pair as two glyphs (German Auf|lage: no ligature across a word joint) is judged
    against a setting that breaks the ligature there too; lib:3c16fac66fdd p370's four Auflage, 7 glyph findings"""

    def test_unligature(self):
        u = judge.unligature
        self.assertEqual(u("Auflage, 3. Auflage", [False, False]), "Auf{}lage, 3. Auf{}lage")
        self.assertEqual(u("Auflage flach", [False, True]), "Auf{}lage flach")        # in order, page by page
        self.assertEqual(u("Auflage flach", [True]), "Auflage flach")                  # counts differ: as it is
        self.assertEqual(u("Auflage", [True]), "Auflage")                              # the page's ligature
        self.assertEqual(u("Auflage", []), "Auflage")
        self.assertEqual(u(r"\flat $f l$ \ref{fl} \begin{flalign} offen", [False]),
                         r"\flat $f l$ \ref{fl} \begin{flalign} of{}fen")              # not maths, a name, a label

    def test_f_pairs(self):
        f = lambda ch, x0, x1: (ch, x0, 0, x0, 0, x1, 1, "F", 10)
        self.assertEqual(judge.f_pairs([f("f", 0, 3), f("l", 3, 3), f("a", 3, 6)]), [True])    # fl: l zero-width
        self.assertEqual(judge.f_pairs([f("f", 0, 3), f("l", 3.1, 5), f("a", 5, 8)]), [False])
        self.assertEqual(judge.f_pairs([f("a", 0, 3), f("x", 3.1, 5)]), [])

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_broken_ligature_pairs(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-lig-") as d:
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[12pt]{article}\\usepackage[T1]{fontenc}\\pagestyle{empty}\n\\begin{document}\n"
                         "\\noindent Die Auf{}lage und die Auf{}lage, schief und flach.\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout
            bs = [tuple(float(v) for v in m) for m in WORD.findall(x)]
            b = (min(v[0] for v in bs), min(v[1] for v in bs), max(v[2] for v in bs), max(v[3] for v in bs))
            w, h = judge.page_size(pdf, 1)
            k = 200 / 72
            doc = {"pages": [{"page": 1, "page_width": round(w * k), "page_height": round(h * k), "lines": [
                {"type": "text", "text": "Die Auflage und die Auflage, schief und flach.", "region": {
                    "top_left_x": int(b[0] * k) - 2, "top_left_y": int(b[1] * k) - 2,
                    "width": int((b[2] - b[0]) * k) + 4, "height": int((b[3] - b[1]) * k) + 4}}]}]}
            lj = os.path.join(d, "r.lines.json")
            with open(lj, "w") as fh:
                json.dump(doc, fh)
            out = io.StringIO()
            res = judge.judge(pdf, 1, lj, os.path.join(d, "w"), out=out, route="glyph", setter=False)
            self.assertGreater(res["glyphs"], 35)
            self.assertEqual(res["glyph"], 0, [l for l in out.getvalue().splitlines() if l.startswith("G ")
                                               and l.split()[-1] == "g"])


class JudgePageRules(unittest.TestCase):
    """J9: the page's rules are found once from the page, not in the reading's formula lines and boxes; a reading that
    types a formula as text is charged for its rules (2103.01507 p118: MathPix rules_a 0, ours 26)"""

    @staticmethod
    def bar(x0, x1, y):
        return [(x, yy) for x in range(x0, x1) for yy in (y, y + 1)]

    def test_page_rules_maths_test(self):
        g = lambda ch, x0, y0, x1, y1, f: (ch, x0 / judge.S, y1 / judge.S, x0 / judge.S, y0 / judge.S, x1 / judge.S,
                                           y1 / judge.S, f, 10)
        bar = self.bar(100, 160, 200)
        frac_maths = [g("a", 110, 170, 130, 195, "CMMI10")]
        self.assertEqual(len(judge.page_rules([(bar, 0)], frac_maths)), 1)                  # a maths glyph over it
        frac_text = [g("1", 102, 170, 158, 195, "CMR10"), g("2", 102, 210, 158, 235, "CMR10")]   # 1805 p3: 757-817
                                                                                    # over a 759-819 bar
        self.assertEqual(len(judge.page_rules([(bar, 0)], frac_text)), 1)                   # text above and below
        self.assertEqual(judge.page_rules([(bar, 0)], [g("1", 102, 160, 158, 185, "CMR10")]), [])   # above only,
                                                                                    # 15 px off: no fraction, no underline
        head = [g("5", 150, 170, 160, 195, "CMR10"), g("x", 100, 210, 110, 235, "CMR10")]   # 1/6 of the bar each
        self.assertEqual(judge.page_rules([(bar, 0)], head), [])                            # a running head's rule
        q = [g("Q", 105, 210, 156, 257, "Times-Italic")]                         # 3fe7 p328: 8 px under, 85 %
        self.assertEqual(len(judge.page_rules([(bar, 0)], q)), 1)                           # an overline on text
        self.assertEqual(judge.page_rules([(bar, 0)], [g("Q", 105, 240, 156, 287, "Times-Italic")]), [])  # 38 px: no
        self.assertEqual(judge.page_rules([(bar, 0)], [g("a", 110, 100, 130, 125, "CMMI10")]), [])   # too far
        self.assertEqual(judge.page_rules([(bar, len(bar))], frac_maths), [])               # glyph ink: not a rule

    def test_table_rules(self):
        w, h = 800, 200
        grey = bytearray(b"\xff" * (w * h))
        for y in range(20, 101):                                       # a frame's sides between y 20 and 100
            for x in (10, 11, 410, 411):
                grey[y * w + x] = 0
        page = (w, h, bytes(grey))
        frame = [self.bar(10, 412, 20), self.bar(10, 412, 100)]
        self.assertEqual(judge.table_rules(frame, page), set())                     # a \boxed frame's two edges
        table2 = [self.bar(450, 790, 20), self.bar(450, 790, 100)]
        self.assertEqual(judge.table_rules(table2, page), {0, 1})                  # two edges, no sides: a table
        table3 = [self.bar(10, 412, 20), self.bar(10, 412, 60), self.bar(10, 412, 100)]
        self.assertEqual(judge.table_rules(table3, page), {0, 1, 2})               # three: a table, sides or not
        self.assertEqual(judge.table_rules([self.bar(450, 675, 20), self.bar(450, 675, 100)], page), set())  # two
        # equal 225 px overlines (1511.08771 p2709's 138600 and 138600'): no table

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_rules_a_is_the_pages(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-pagerules-") as d:
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[12pt]{article}\\pagestyle{empty}\n\\begin{document}\n"
                         "\\noindent The ratio $\\frac{a}{b}$ and $\\overline{xy}$ hold.\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout
            bs = [tuple(float(v) for v in m) for m in WORD.findall(x)]
            b = (min(v[0] for v in bs), min(v[1] for v in bs), max(v[2] for v in bs), max(v[3] for v in bs))
            w, h = judge.page_size(pdf, 1)
            k = 200 / 72
            got = {}
            for name, text in (("maths", "The ratio $\\frac{a}{b}$ and $\\overline{xy}$ hold."),
                               ("text", "The ratio a/b and xy hold.")):
                doc = {"pages": [{"page": 1, "page_width": round(w * k), "page_height": round(h * k), "lines": [
                    {"type": "text", "text": text, "region": {
                        "top_left_x": int(b[0] * k) - 2, "top_left_y": int(b[1] * k) - 2,
                        "width": int((b[2] - b[0]) * k) + 4, "height": int((b[3] - b[1]) * k) + 4}}]}]}
                lj = os.path.join(d, name + ".lines.json")
                with open(lj, "w") as fh:
                    json.dump(doc, fh)
                got[name] = judge.judge(pdf, 1, lj, os.path.join(d, "w-" + name), out=io.StringIO(), route="glyph",
                                        setter=False)
            self.assertEqual(got["maths"]["rules_a"], 2)                       # the bar and the overline
            self.assertEqual(got["text"]["rules_a"], got["maths"]["rules_a"])   # the page's, whatever the reading
            self.assertEqual(got["maths"]["rules_missing"], 0)
            self.assertEqual(got["text"]["rules_missing"], 2)                  # before J9: rules_a 0, nothing missing


class JudgeRenderedRulesSameTest(unittest.TestCase):
    """J10: a rendered rule is kept by the page side's own rule (page_rules, the reading's glyphs); before, only a bar
    over a maths-font glyph was, so a faithful reading's bars over text digits could never pair (1511.08771 p2709's 8
    overlines over CMBX numbers: 8 missing, 0 invented)"""

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_bars_over_text_digits_pair(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-j10-") as d:
            line = "Half $\\tfrac{1}{2}$ and $\\overline{\\mathbf{138600}}$ here."
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[12pt]{article}\\usepackage{amsmath}\\pagestyle{empty}\n\\begin{document}\n"
                         "\\noindent " + line + "\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout
            bs = [tuple(float(v) for v in m) for m in WORD.findall(x)]
            b = (min(v[0] for v in bs), min(v[1] for v in bs), max(v[2] for v in bs), max(v[3] for v in bs))
            w, h = judge.page_size(pdf, 1)
            k = 200 / 72
            doc = {"pages": [{"page": 1, "page_width": round(w * k), "page_height": round(h * k), "lines": [
                {"type": "text", "text": line, "region": {
                    "top_left_x": int(b[0] * k) - 2, "top_left_y": int(b[1] * k) - 2,
                    "width": int((b[2] - b[0]) * k) + 4, "height": int((b[3] - b[1]) * k) + 4}}]}]}
            lj = os.path.join(d, "r.lines.json")
            with open(lj, "w") as fh:
                json.dump(doc, fh)
            out = io.StringIO()
            res = judge.judge(pdf, 1, lj, os.path.join(d, "w"), out=out, route="glyph", setter=False)
            rl = [l for l in out.getvalue().splitlines() if l.startswith("R ")]
            self.assertEqual(res["rules_a"], 2, rl)                         # the \tfrac bar and the overline
            self.assertEqual((res["rules_missing"], res["rules_invented"]), (0, 0), rl)   # before J10: 2 missing

    def test_own_quad_pad(self):
        """0864 p4 L168 (board102): a rotated label set upright; the small-caps R's top stroke (rows 26-27) pokes 1.25 px
        out of its own quad (top 27.25) and was an invented rule in two columns. With OWN_PAD it is the glyph's ink"""
        stroke = [(x, y) for x in range(125, 137) for y in (26, 27)]
        r_quad = (124.0, 27.25, 144.0, 48.0)
        self.assertTrue(judge.inside_quads(stroke, [r_quad], judge.OWN_PAD))
        self.assertFalse(judge.inside_quads(stroke, [r_quad], 1))                   # the 1 px pad: outside
        bar = [(x, y) for x in range(125, 137) for y in (20, 21)]                   # 6 px above it: an overline
        self.assertFalse(judge.inside_quads(bar, [r_quad], judge.OWN_PAD))
        # held-out lib:b5bb54d3f554 p163: mathptmx's sigma strokes 3.5 px past its own quad (24 x 5, joined to it)
        sigma_quad, top = (188.0, 50.0, 221.0, 78.0), [(x, y) for x in range(201, 225) for y in range(49, 54)]
        self.assertTrue(judge.inside_quads(top, [sigma_quad], judge.OWN_PAD))

    def test_a_planted_bar_past_the_own_pad_is_still_ink_of_its_own(self):
        """coordinator, 2026-12-02: the wider pad must not hide a reading's extra ink. Only ink joined to a glyph and
        within OWN_PAD of its own quad is the glyph's: a joined bar reaching 5 px or more past it stays a rule
        candidate (a bar free of every glyph is one at any pad)"""
        sigma_quad = (188.0, 50.0, 221.0, 78.0)
        for past in (5, 8, 20):
            bar = [(x, y) for x in range(205, 221 + past) for y in (60, 61)]
            self.assertFalse(judge.inside_quads(bar, [sigma_quad], judge.OWN_PAD), past)

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_misplaced_hyphen_is_no_rule(self):
        """c9da p68 MathPix L23: the reading sets "-valued functor." inside a superscript; its hyphen, away from the
        page's, is the hyphen glyph's own ink, not an invented rule"""
        with tempfile.TemporaryDirectory(prefix="test-judge-j10h-") as d:
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[12pt]{article}\\usepackage{amsmath}\\pagestyle{empty}\n\\begin{document}\n"
                         "\\noindent the $\\operatorname{Mod}_{\\mathbf{Z}}^{\\mathrm{cn}}$-valued functor.\n"
                         "\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout
            bs = [tuple(float(v) for v in m) for m in WORD.findall(x)]
            b = (min(v[0] for v in bs), min(v[1] for v in bs), max(v[2] for v in bs), max(v[3] for v in bs))
            w, h = judge.page_size(pdf, 1)
            k = 200 / 72
            doc = {"pages": [{"page": 1, "page_width": round(w * k), "page_height": round(h * k), "lines": [
                {"type": "text", "text": "the \\(\\operatorname{Mod}_{\\mathbf{Z}}^{\\text {cn-valued functor. }}\\)",
                 "region": {"top_left_x": int(b[0] * k) - 2, "top_left_y": int(b[1] * k) - 2,
                            "width": int((b[2] - b[0]) * k) + 4, "height": int((b[3] - b[1]) * k) + 4}}]}]}
            lj = os.path.join(d, "r.lines.json")
            with open(lj, "w") as fh:
                json.dump(doc, fh)
            out = io.StringIO()
            res = judge.judge(pdf, 1, lj, os.path.join(d, "w"), out=out, route="glyph", setter=False)
            self.assertGreater(res["glyphs"], 10)
            self.assertEqual(res["rules_invented"], 0, [l for l in out.getvalue().splitlines() if l.startswith("R ")])


class JudgeJ11(unittest.TestCase):
    """J11: (a) a ligature the page JOINS at the very start of a line is the line's, though a reading's box drawn tight
    to the ink starts a fraction right of the glyph's origin (lib:69bc5c71b881 p16 L34: f_i at 340.0, the box at
    340.8; the setter set f and i apart and both were flagged); (b) a page glyph and a rendered one of one character in
    the same place pair however the order-based passes left them (lib:3fe71b4ef018 p328 L20's 2)"""

    def test_coincident(self):
        g = lambda ch, x0, y0, x1, y1: (ch, x0, y1, x0, y0, x1, y1, "F", 10)
        a2, b2 = g("2", 100, 50, 105, 57), g("2", 100, 50.2, 105, 57.2)
        a3, b3 = g("3", 200, 50, 205, 57), g("2", 200, 50, 205, 57)            # another character in that place
        b_far = g("2", 120, 50, 125, 57)
        pairs, ua, ub = judge.coincident([], [a2, a3], [b3, b2, b_far], [a2, a3], [b3, b2, b_far])
        self.assertIn((a2, b2), pairs)                                          # same character, same place: a pair
        self.assertEqual(ua, [a3])
        self.assertEqual(sorted(ub), sorted([b3, b_far]))
        self.assertEqual(judge.coincident([], [], [b2], [], [b2]), ([], [], [b2]))

    def test_coincident_is_a_best_matching(self):
        """audit A17: greedy took A1-B1 and left A2; the best matching is A1-B2 and A2-B1. Quads from intervals that
        give the auditor's IoUs: A1-B1 .667, A1-B2 .538, A2-B1 .667, A2-B2 .176"""
        g = lambda x0, x1: ("x", x0, 10, x0, 0, x1, 10, "F", 10)
        A1, A2, B1, B2 = g(0, 10), g(4, 14), g(2, 12), g(-3, 7)
        self.assertAlmostEqual(judge.iou_quads(A1, B1), 2 / 3, 3)
        self.assertAlmostEqual(judge.iou_quads(A1, B2), 7 / 13, 3)
        self.assertAlmostEqual(judge.iou_quads(A2, B2), 3 / 17, 3)
        anchor = (g(50, 60), g(50, 60))                          # a pair already made: the line's offset is 0
        for ua in ([A1, A2], [A2, A1]):                          # the leftovers' order does not matter
            for ub in ([B1, B2], [B2, B1]):
                pairs, la, lb = judge.coincident([anchor], ua, ub, [], [])
                self.assertEqual((la, lb), ([], []), (ua, ub))
                self.assertEqual({(id(a), id(b)) for a, b in pairs[1:]}, {(id(A1), id(B2)), (id(A2), id(B1))})

    def test_best_matching_against_brute_force(self):
        rng = random.Random(17)

        def brute(na, nb, E):
            for k in range(min(na, nb), 0, -1):
                ws = [sum(E[e] for e in zip(As, Bs)) for As in itertools.combinations(range(na), k)
                      for Bs in itertools.permutations(range(nb), k) if all(e in E for e in zip(As, Bs))]
                if ws:
                    return k, max(ws)
            return 0, 0.0
        for _ in range(200):
            na, nb = rng.randint(1, 5), rng.randint(1, 5)
            E = {(i, j): round(rng.uniform(0.5, 1), 3) for i in range(na) for j in range(nb) if rng.random() < 0.5}
            got = judge.best_matching(na, nb, E)
            self.assertEqual(len({i for i, _ in got}), len(got))
            self.assertEqual(len({j for _, j in got}), len(got))
            self.assertTrue(all(e in E for e in got))
            k, w = brute(na, nb, E)
            self.assertEqual((len(got), round(sum(E[e] for e in got), 6)), (k, round(w, 6)), E)

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_line_start_ligature_is_the_lines(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-j11-") as d:
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[12pt]{article}\\usepackage[T1]{fontenc}\\pagestyle{empty}\n"
                         "\\begin{document}\n\\noindent field and other words\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            tr = subprocess.run(["mutool", "trace", pdf, "1"], capture_output=True, text=True, check=True).stdout
            first = re.findall(r'glyph="([^"]*)" x="([\d.]+)"', tr)[0]
            self.assertEqual(first[0], "fi")                                    # the fixture holds the case
            ox = float(first[1]) * judge.S
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout
            bs = [tuple(float(v) for v in m) for m in WORD.findall(x)]
            b = (min(v[0] for v in bs), min(v[1] for v in bs), max(v[2] for v in bs), max(v[3] for v in bs))
            w, h = judge.page_size(pdf, 1)
            x0 = math.floor(ox) + 1                     # the box starts right of the ligature's origin (69bc: 0.8 px)
            doc = {"pages": [{"page": 1, "page_width": round(w * 400 / 72), "page_height": round(h * 400 / 72),
                              "lines": [{"type": "text", "text": "field and other words", "region": {
                                  "top_left_x": x0, "top_left_y": int(b[1] * judge.S) - 4,
                                  "width": int(b[2] * judge.S) + 4 - x0, "height": int((b[3] - b[1]) * judge.S) + 8}}]}]}
            lj = os.path.join(d, "r.lines.json")
            with open(lj, "w") as fh:
                json.dump(doc, fh)
            out = io.StringIO()
            res = judge.judge(pdf, 1, lj, os.path.join(d, "w"), out=out, route="glyph")
            self.assertIn("set by setter", out.getvalue().splitlines()[0])
            self.assertEqual(res["glyph"], 0, [l for l in out.getvalue().splitlines() if l.startswith("G ")][:3])   # 2


class JudgeGreedyPasses(unittest.TestCase):
    """audit A17's follow-up: repair() and twins() chose their pairs greedily, best candidate first, as coincident()
    did; each now takes a best matching (judge.best_matching)"""

    def test_repair_two_by_two(self):
        """line positions x/100: A1 .02, A2 .04, B1 .02, B2 .00, within near .03: A1-B1 0, A1-B2 .02, A2-B1 .02,
        A2-B2 .04 (out). Greedy took A1-B1 and left A2 and B2; the best is A1-B2 and A2-B1"""
        g = lambda ch, x: (ch, x, 10, x, 0, x + 1, 10, "F", 10)
        A1, A2, B1, B2 = g("x", 2), g("x", 4), g("x", 2), g("x", 0)
        qa0, qa1, qb0, qb1 = g("q", 0), g("q", 100), g("q", 0), g("q", 100)
        for ua in ([A1, A2], [A2, A1]):
            for ub in ([B1, B2], [B2, B1]):
                pairs, la, lb = judge.repair([(qa0, qb0), (qa1, qb1)], ua, ub, [qa0, A1, A2, qa1], [qb0, B2, B1, qb1])
                self.assertEqual((la, lb), ([], []))
                self.assertEqual({(id(a), id(b)) for a, b in pairs[2:]}, {(id(A1), id(B2)), (id(A2), id(B1))})

    def test_twins_least_total_distance(self):
        """twins' own rule done exhaustively: as many pairs as the character had, each rendered glyph in its partner's
        column, the least total distance, kept where shorter. Greedy (nearest first) was longer in 2,787 of 20,000
        random stacks; here 300 of them, seeded"""
        rng = random.Random(5)
        anchor = (("q", 50, 50, 50, 46, 53, 50, "F", 4.0),) * 2
        for _ in range(300):
            n = rng.randint(2, 4)
            g = lambda x, y: ("x", x, y, x, y - 4, x + 3, y, "F", 4.0)
            A = [g(rng.choice([0, 1.5, 3]), rng.choice([0, 10, 20])) for _ in range(n)]
            B = [g(rng.choice([0, 1.5, 3]), rng.choice([0, 10, 20])) for _ in range(n)]
            pairs = [anchor] * 5 + list(zip(A, B))                # 5 > n: the line's median offset is 0
            out, ua, ub = judge.twins(pairs, [], [])
            self.assertEqual((len(out), ua, ub), (len(pairs), [], []))
            d = lambda a, b: math.hypot(a[1] - b[1], a[2] - b[2])            # the anchors make the offset 0
            col = [a[1] for a in A]
            best = min((sum(d(A[i], B[j]) for i, j in zip(range(n), Js)) for Js in itertools.permutations(range(n))
                        if all(abs(A[i][1] - col[j]) <= 2.0 for i, j in zip(range(n), Js))), default=None)
            got = sum(d(a, b) for a, b in out if a[0] == "x")
            cur = sum(d(a, b) for a, b in zip(A, B))
            self.assertAlmostEqual(got, min(best, cur), 6, (A, B))


class JudgeMathAlphanumerics(unittest.TestCase):
    """A Mathematical Alphanumeric Symbol pairs as its letter. The judge sets a reading's $i$ in LibertineMathMI, whose
    ToUnicode says U+1D456; a page whose map says i for the same letter (board 1805.01788 p3, LinLibertineI7: 20 of
    35 unpaired_B) left both sides unpaired. Here the page sets i and j as Libertine text italics, mapped ASCII."""

    def test_fold(self):
        self.assertEqual([judge.math_alpha(c) for c in ("&#x1d456;", "&#x1D457;", "&#x1d6fc;", "&#x1d7d9;", "&#x1d455;",
                                                         "&#x2212;", "i")],
                         ["i", "j", "&#x3b1;", "1", "&#x1d455;", "&#x2212;", "i"])

    def test_a_symbol_form_stays_itself(self):
        """TeX's \\phi is the PHI SYMBOL (U+1D719), \\varphi the SMALL PHI (U+1D711). NFKC takes the symbol on to
        U+03C6, so both read as one character and only the ink was left to tell them: held-out 3197517.3201354 p7
        ours L36, \\phi against the page's loopy LinLibertineI phi, xor 75 solid 6, passed at THRESHOLD"""
        self.assertEqual([judge.math_alpha(c) for c in ("&#x1d719;", "&#x1d711;", "&#x1d716;", "&#x1d700;",
                                                         "&#x1d717;", "&#x1d703;", "&#x1d71a;", "&#x1d71b;",
                                                         "&#x1d718;", "&#x1d753;")],
                         ["&#x3d5;", "&#x3c6;", "&#x3f5;", "&#x3b5;", "&#x3d1;", "&#x3b8;", "&#x3f1;", "&#x3d6;",
                          "&#x3f0;", "&#x3d5;"])
        self.assertEqual(judge.aligned("&#x1d719;"), "\u03d5", "the alignment keys the symbol apart (TEXT_VARIANTS)")
        self.assertTrue(judge.twin_strict("&#x3c6;", judge.math_alpha("&#x1d719;"), "phi"),
                        "the page's phi (its name says U+03C6) against \\phi: another character")
        self.assertTrue(judge.one_character("&#x3c6;", judge.math_alpha("&#x1d719;")), "one letter to the TEXT test")

    def test_variation_selectors_are_not_glyphs(self):
        for c in ("&#xfe01;", "&#xFE0F;", "&#xe0100;", "&#xe01ef;"):
            self.assertTrue(judge.VARIATION.fullmatch(c), c)
        for c in ("&#x2211;", "&#xfe10;", "&#xe01f0;", "i"):
            self.assertFalse(judge.VARIATION.fullmatch(c), c)

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_display_sum_pairs_alone(self):
        """the reading's display sum set from txexs reads U+2211 U+FE01: the selector is no unpaired glyph"""
        with tempfile.TemporaryDirectory(prefix="test-judge-vs-") as d:
            pre = "\\usepackage{libertine}\\usepackage[libertine]{newtxmath}\n"
            _accent_case(d, "s", "Let $x = \\displaystyle\\sum_i y_i$ here.",
                         "Let \\(x = \\displaystyle\\sum_i y_i\\) here.", pre)
            out = io.StringIO()
            res = judge.judge(os.path.join(d, "s", "page.pdf"), 1, os.path.join(d, "s", "r.lines.json"),
                              os.path.join(d, "s", "g"), out=out, route="glyph", setter=False)
            lines = out.getvalue().splitlines()
            self.assertEqual([ln for ln in lines if "fe0" in ln.lower()], [])
            self.assertTrue([ln for ln in lines if ln.startswith("G L0 &#x2211; &#x2211; 1 ")], lines)

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_libertine_maths_letters_pair_with_ascii(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-malpha-") as d:
            pre = "\\usepackage{libertine}\\usepackage[libertine]{newtxmath}\n"
            _accent_case(d, "a", "For every $x$, \\textit{i} and \\textit{j} here.",   # $x$: the page's maths font
                         "For every \\(x\\), \\(i\\) and \\(j\\) here.", pre)
            out = io.StringIO()
            res = judge.judge(os.path.join(d, "a", "page.pdf"), 1, os.path.join(d, "a", "r.lines.json"),
                              os.path.join(d, "a", "g"), out=out, route="glyph", setter=False)
            lines = out.getvalue().splitlines()
            self.assertEqual([ln for ln in lines if ln.startswith("U ")], [])
            ij = sorted(ln.split()[2] for ln in lines if ln.startswith("G ") and ln.split()[2] in "ij"
                        and ln.split()[4] == "1")
            self.assertEqual(ij, ["i", "j"], lines)
            self.assertEqual((res["unpaired_A"], res["unpaired_B"]), (0, 0))


class JudgeMathFamilies(unittest.TestCase):
    """A page set with mathabx (fonts TeX-matha/TeX-mathb, or matha/mathb) is judged with mathabx loaded: its \\in
    and \\geq are its own designs, and set from Computer Modern they differ in shape -- board lib:c9daf79960c3 p68
    counted each \\in twice, once as a glyph finding and once as an invented rule (6 rules on every column)."""

    def pick(self, font):
        return [p for r, p in judge.MATHFAM if re.search(r, font)]

    def test_mathabx_fonts_load_mathabx(self):
        for f in ("TeX-matha12", "TeX-matha6", "TeX-mathb10", "matha10", "mathb8"):
            self.assertEqual(self.pick(f), [r"\usepackage{mathabx}"], f)

    def test_other_maths_fonts_do_not(self):
        for f in ("CMSY10", "CMMI10", "MSBM10", "TeX-mathx12", "LMMathSymbols10-Regular", "TeX-mathit10", "mathpazo"):
            self.assertNotIn(r"\usepackage{mathabx}", self.pick(f), f)

    def test_mathtime_loads_mathptmx(self):
        """MathTime (MTMI, MTMIB, MTSYN, MTEX; board lib:c57ac038ae5f p293, lib:3fe71b4ef018 p328) has no free
        version; mathptmx is its Times-based relative: set from CMMI its italics and its \\mathrm words (Times on the
        page) differ in shape (p293: MathTime flags 127 -> 58, Times-Roman 66 -> 31)"""
        for f in ("QtxpctLqshvdMTMI", "HcxldrTdxpbjMTMIB", "JnskryTvgfgxMTSYN", "YtllkcRjyfrxMTEX", "MTMI", "MTSY"):
            self.assertEqual(self.pick(f), [r"\usepackage{mathptmx}"], f)
        for f in ("CMMI10", "CMSY10", "Times-Roman", "NimbusRomNo9L-Regu", "TeX-matha10"):
            self.assertNotIn(r"\usepackage{mathptmx}", self.pick(f), f)

    def test_a_symbol_package_needs_the_page_s_symbols(self):
        """MnSymbol, fdsymbol and mathabx redeclare CM's symbols and delimiters: loaded only where their fonts draw
        more of the page's symbols than CMSY and CMEX (outside 7b2e2096-53: MnSymbol10 for ⟪ ⟫ alone, CMSY 32
        symbols; with the package its CMR10 ( ) were set in MnSymbol's, 96 of 122 glyph findings)"""
        k = lambda *fk: collections.Counter({(f, kk): n for f, kk, n in fk})
        mn, fd, ab = r"\usepackage{MnSymbol}", r"\usepackage{fdsymbol}", r"\usepackage{mathabx}"
        few = k(("MnSymbol10", "O", 2), ("CMSY10", "O", 32), ("CMR10", "O", 92))
        self.assertEqual(judge.symbol_packages([mn], few), [judge.MNSYMBOL_ANGLES])
        many = k(("MnSymbol10", "O", 40), ("CMSY10", "O", 3), ("CMR10", "O", 92))
        self.assertEqual(judge.symbol_packages(["\\usepackage{mathpazo}", mn], many), ["\\usepackage{mathpazo}", mn])
        self.assertEqual(judge.symbol_packages([mn], k(("MnSymbol10", "O", 3), ("CMEX10", "O", 3))),
                         [judge.MNSYMBOL_ANGLES], "a tie keeps CM")
        self.assertEqual(judge.symbol_packages([fd], k(("FdSymbolA", "O", 1), ("CMSY10", "O", 5))), [])
        self.assertEqual(judge.symbol_packages([fd], k(("FdSymbolA", "O", 6), ("CMSY10", "O", 5))), [fd])
        self.assertEqual(judge.symbol_packages([ab], k(("TeX-matha10", "O", 1), ("LMMathSymbols10-Regular", "O", 4))),
                         [])
        self.assertEqual(judge.symbol_packages([ab], k(("TeX-mathb10", "O", 9), ("CMSY10", "O", 4))), [ab])
        self.assertEqual(judge.symbol_packages(["\\usepackage{esint}"], few), ["\\usepackage{esint}"],
                         "a package that sets its own characters only stays")

    @unittest.skipUnless(shutil.which("pdflatex") and shutil.which("mutool"), "needs pdflatex and mutool")
    def test_a_figure_s_scaled_cm_digits_do_not_make_the_maths_digits_cm_s(self):
        """CM_OPERATORS (the maths digits from OT1 cmr) takes only CMR digits drawn near their design size: a figure's
        CMR17 digits scaled to 4.4 pt (outside lib:aba2be33c0a6 p14) did set every maths digit of a Libertine page in
        CMR, 17 glyph findings; CMR7 script digits at 7 pt (eqlists 2107.03771) still do"""
        with tempfile.TemporaryDirectory(prefix="test-judge-cmdigits-", dir=os.environ.get("TMPDIR")) as d:
            def page(name, extra):
                with open(os.path.join(d, name + ".tex"), "w") as fh:
                    fh.write("\\documentclass{article}\\usepackage{libertine}\\usepackage[libertine]{newtxmath}"
                             "\\usepackage{graphicx}\\pagestyle{empty}\\begin{document}"
                             + "".join("Text $x_{12} + y_{34} = 56$ and more.\\par " for _ in range(4))
                             + extra + "\\end{document}\n")
                subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", name + ".tex"], cwd=d,
                               capture_output=True, check=True)
                return os.path.join(d, name + ".pdf")
            cmr = lambda z: "{\\fontencoding{OT1}\\fontfamily{cmr}\\fontsize{%s}{%s}\\selectfont 0123456789}" % (z, z)
            fig = page("fig", "\\scalebox{0.26}{%s}" % cmr("17.28"))
            self.assertEqual(judge.cm_digits_typeset(fig, 1), 0)
            self.assertNotIn(judge.CM_OPERATORS, judge.font_preamble(fig, 1)[1])
            scripts = page("scripts", cmr("7"))
            self.assertEqual(judge.cm_digits_typeset(scripts, 1), 10)
            self.assertIn(judge.CM_OPERATORS, judge.font_preamble(scripts, 1)[1])

    @unittest.skipUnless(shutil.which("pdflatex") and shutil.which("mutool"), "needs pdflatex and mutool")
    def test_a_cm_page_with_mnsymbol_s_double_angles_keeps_cm_s_symbols(self):
        """the entry: font_preamble on a CM page that draws only ⟪ ⟫ from MnSymbol does not load the package, and the
        angles still come from MnSymbol's font; a page set in MnSymbol keeps it"""
        with tempfile.TemporaryDirectory(prefix="test-judge-mnsymbol-", dir=os.environ.get("TMPDIR")) as d:
            def page(name, pre, body):
                with open(os.path.join(d, name + ".tex"), "w") as fh:
                    fh.write("\\documentclass{article}" + pre + "\\pagestyle{empty}\\begin{document}" + body
                             + "\\end{document}\n")
                subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", name + ".tex"], cwd=d,
                               capture_output=True, check=True)
                return os.path.join(d, name + ".pdf")
            body = "".join("$f(x) = (a+b) \\in [c, d] \\leq e \\to g \\times h$\\par " for _ in range(4))
            cm = page("cm", judge.MNSYMBOL_ANGLES, body + "$\\llangle x \\rrangle$")
            _, pre = judge.font_preamble(cm, 1)
            self.assertNotIn(r"\usepackage{MnSymbol}", pre)
            self.assertIn(judge.MNSYMBOL_ANGLES, pre)
            mn = page("mn", "\\usepackage{MnSymbol}", body + "$\\llangle x \\rrangle$")
            self.assertIn(r"\usepackage{MnSymbol}", judge.font_preamble(mn, 1)[1])


class JudgeStyleNames(unittest.TestCase):
    """style() reads the face from the font's own name: a subset tag (ABCDEF+) and a producer's obfuscation prefix
    (one or two capitalised consonant-only six-letter words: "Lxcbxs", board lib:c57ac038ae5f) are not part of it --
    "YvftdhLxcbxsTimes-Italic" read "bi" because "cbxs" holds "bx". Small caps are a face of their own ("c")."""

    def test_prefixes_are_not_the_name(self):
        self.assertEqual(judge.style("YvftdhLxcbxsTimes-Italic"), "i")
        self.assertEqual(judge.style("KXBANU+YvftdhLxcbxsTimes-Italic"), "i")
        self.assertEqual(judge.style("XBHUGF+VctcqrYchftkTimes-BoldItalic"), "bi")
        self.assertEqual(judge.style("FjpnnhJgjywlTimes-Bold"), "b")
        self.assertEqual(judge.style("HffcmrYvygwvTimes-Roman"), "")
        self.assertEqual(judge.style("JSLHNA+XtrrcfCMMI6"), "xi")

    def test_real_names_keep_their_words(self):     # a name made of real words is not a prefix
        self.assertEqual(judge.style("NimbusRomNo9L-MediItal"), "bi")
        self.assertEqual(judge.style("Helvetica-Bold"), "b")
        self.assertEqual(judge.style("MediumItalic"), "bi")
        self.assertEqual(judge.style("CMBX10"), "b")

    def test_elseviers_hashed_names(self):
        """AdvTT<hash>.I / .B (pomp_2024 p13): "tt7" in the hash read typewriter, and its italic program became the
        page's own typewriter, so a table head printed italic and read plain was counted as nothing"""
        self.assertEqual(judge.style("MPIILE+AdvTT74b11a14.I"), "i")
        self.assertEqual(judge.style("AdvTT7ba55b3c.B"), "b")
        self.assertEqual(judge.style("AdvTT3f84b51d.BI"), "bi")
        self.assertEqual(judge.style("AdvTTc5020120"), "")
        self.assertEqual(judge.style("SFTT1000"), "m", "cm-super's typewriter keeps its tt and digits")
        self.assertEqual(judge.style("CMTT10"), "m")

    def test_small_caps(self):
        self.assertEqual(judge.style("LnrnjhTimes-RomanSmallCaps"), "c")
        self.assertEqual(judge.style("LnrnjhTimes-RomanSmallCa"), "c")     # mutool's stext cuts names at 24 (p328)
        self.assertEqual(judge.style("CMCSC10"), "c")
        self.assertEqual(judge.style("Times-Roman"), "")

    def test_mathtime_names(self):
        """MathTime subsets (board18 lib:c57ac038ae5f p293) are maths fonts: MTMI math italic, MTMIB bold math
        italic, MTSYN symbols, MTEX the extension font. They read "" until 2026-11-21, so 285 of the page's paired
        glyphs compared a plain A face against an italic or maths B face."""
        self.assertEqual(judge.style("QtxpctLqshvdMTMI"), "xi")
        self.assertEqual(judge.style("HcxldrTdxpbjMTMIB"), "xbi")
        self.assertEqual(judge.style("JnskryTvgfgxMTSYN"), "x")
        self.assertEqual(judge.style("YtllkcRjyfrxMTEX"), "x")
        self.assertEqual(judge.style("ABCDEF+MT2MIT"), "xi")
        self.assertEqual(judge.style("MT2SYT"), "x")
        self.assertEqual(judge.style("MTSYB"), "xb")
        for name in ("Mtpro", "MTimes-Roman", "Smtmi", "HffcmrYvygwvTimes-Roman"):   # not MathTime
            self.assertNotIn("x", judge.style(name), name)

    def test_unsettable_faces(self):
        """faces with no font program in the TeX tree: MathTime, Optima, Myriad Pro; and Belleek's BLEX, whose
        program TeX has with no metrics (board state 182). The free faces that FAMILIES does not map either
        (cm-super, newtx, bbold, esint) are settable and stay measured."""
        for name in ("QtxpctLqshvdMTMI", "HcxldrTdxpbjMTMIB", "JnskryTvgfgxMTSYN", "YtllkcRjyfrxMTEX", "MT2SYT",
                     "ABCDEF+Optima-Bold", "MyriadPro-Bold", "PDBEHA+HelveticaNeueLTStd-LtCn",
                     "PDBEAN+HelveticaNeueLTStd-BdCn", "HelveticaNeue-CondensedBold",     # J8: Neue condensed
                     "BLEX"):
            self.assertTrue(judge.unsettable(name), name)
        for name in ("SFBX1000", "txsys", "rtxr", "BBOLD7", "Gdvdkgesint10", "MTimes-Roman",
                     "HffcmrYvygwvTimes-Roman", "CMMI10", "HelveticaNeueLTStd-Roman", "HelveticaNeue-Bold",
                     "Helvetica-Narrow"):
            self.assertFalse(judge.unsettable(name), name)
        self.assertTrue(re.search(judge.MATHFONT, "QtxpctLqshvdMTMI"))
        self.assertFalse(re.search(judge.MATHFONT, "HffcmrYvygwvTimes-Roman"))
        # MathTime stays in a line's size vote: without it a display line votes for its script size (p328 L20)
        self.assertFalse(re.search(judge.SIZEVOTE_SKIP, "QtxpctLqshvdMTMI"))
        # CMMI and CMSY vote since T-0158 (their glyphs report the size they are set at); CMEX does not
        self.assertFalse(re.search(judge.SIZEVOTE_SKIP, "JSLHNA+XtrrcfCMMI6"))
        self.assertTrue(re.search(judge.SIZEVOTE_SKIP, "JSLHNA+XtrrcfCMEX10"))


class JudgeDesignSize(unittest.TestCase):
    """The snippets are set with fix-cm: at a size that is not one of LaTeX's own (board lib:6d90e8d27b8b p174: body
    9.63 pt, scripts 6.74 and 4.82 -- LaTeX's 0.7/0.5) the page took its designs by size range (SFRM0900, CMR9, CMR6,
    CMR5), and the judge's .fd files, which list exact sizes only, took SFRM1000, CMR7 or substituted 6 pt for 6.74.
    fix-cm declares the same ranges, so the judge sets the page's own fonts at the page's own sizes. (It replaced
    15e09d9's magnification, which set the 9 pt design scaled by 1.07: scripts 6.42 pt against 6.74.)"""

    def test_set_size_snaps_to_latex_sizes(self):
        """a size within 1.5% of one of LaTeX's own is that size: microtype's font expansion sets a 12 pt design
        at 11.88 and 12.12 pt (board lib:c9daf79960c3 p68), and fix-cm took the 10 pt design for 11.88 (0.0147 ->
        0.0346); p174's 9.63 pt is 3.7% from 10 and stays"""
        bp = 72 / 72.27
        self.assertEqual(judge.set_size(11.879 * bp), 12)
        self.assertEqual(judge.set_size(12.119 * bp), 12)
        # within 0.1% of a LaTeX size: the size as it is, as before fix-cm (board lib:3fe71b4ef018 p328: 10.0004 pt
        # set as exactly 10 moved three pairs of a display, 0.0790 -> 0.0828)
        self.assertEqual(judge.set_size(9.963), 9.963 * 72.27 / 72)
        self.assertAlmostEqual(judge.set_size(10.909), 10.95, places=2)    # 11pt class, in bp
        self.assertAlmostEqual(judge.set_size(9.594), 9.63, places=2)   # p174: not snapped
        self.assertEqual(judge.set_size(6.0), 6)                     # 6.02 pt: 0.4% from 6, snapped
        # never below the size it rounds to: 8 pt is reported as 7.97 bp, 7.9999 pt, and fix-cm takes the 7 pt
        # designs for that (heldout2 lib:9b9d0d0e9249 p22); 10.0004 pt (9.963 bp) stays above 10
        self.assertEqual(judge.set_size(7.97), 8)
        self.assertEqual(judge.set_size(8.966), 9)
        self.assertGreater(judge.set_size(9.963), 10)

    def test_snippets_load_fix_cm_first(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-fixcm-") as wd:
            if not shutil.which("pdflatex"):
                self.skipTest("needs pdflatex")
            judge.compile_lines(["a $x^{2}$ b"], [9.6301], "", wd)
            with open(os.path.join(wd, "lines.tex"), encoding="utf-8") as fh:
                self.assertTrue(fh.read().startswith("\\RequirePackage{fix-cm}\n\\documentclass"))


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class JudgeMagnifiedPage(unittest.TestCase):
    """end to end, p174's shape: a page set at 9.63 pt with fix-cm (T1, scripts at LaTeX's ratios), read back exactly,
    pairs with no glyph finding -- its body in SFRM0900 and its scripts in CMR6/CMMI6 at 6.74 pt"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-mag-")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_page_at_a_non_standard_size(self):
        text = ("Die Integration liefert $x_{k}^{2} = c_{n} - t_{m}^{2} + a_{ij}^{pq} b_{kl}^{rs} + 12^{34}_{56}$ und so "
                "fort.")
        res, out = _accent_case(self.tmp.name, "mag", "\\fontsize{9.63}{11.5}\\selectfont " + text, text,
                                preamble="\\usepackage{fix-cm}\\usepackage[T1]{fontenc}\n")
        self.assertGreater(res["glyphs"], 50)
        fonts = {ln.split()[11].split("+")[-1] for ln in out if ln.startswith("G ")}
        self.assertTrue({"SFRM0900", "CMR6"} <= fonts, fonts)            # the fixture is the case it claims
        self.assertEqual(res["glyph"], 0, [ln for ln in out if ln.startswith("G ") and ln.split()[8] == "1"])


class JudgeDisplayStyleRule(unittest.TestCase):
    """A line typed math or equation is a display (the lines.json schema), set in display style whatever its
    delimiters, for every column alike: ours writes its displays as $...$ and they were set in text style, every
    \\frac at script size (board lib:3fe71b4ef018 p328 L20: 34 -> 57 items once the reader built the fraction
    right). \\[...\\] and $$...$$ are display already and come through unchanged."""

    def test_display_style(self):
        ds = judge.display_style
        self.assertEqual(ds("$\\frac{a}{b}$"), "$\\displaystyle \\frac{a}{b}$")
        self.assertEqual(ds("\\(\\frac{a}{b}\\)"), "\\(\\displaystyle \\frac{a}{b}\\)")
        self.assertEqual(ds("$x = 1$ (14.4.14)"), "$\\displaystyle x = 1$ (14.4.14)")
        self.assertEqual(ds("$a$ and $b$"), "$\\displaystyle a$ and $\\displaystyle b$")
        for same in ("\\[\\frac{a}{b}\\]", "$$\\frac{a}{b}$$", "costs 5\\$ each", "no maths here"):
            self.assertEqual(ds(same), same)

    def test_by_type_not_by_reader(self):
        lt = judge.line_tex
        self.assertEqual(lt({"type": "math", "text": "$\\frac{a}{b}$"}), "$\\displaystyle \\frac{a}{b}$")
        self.assertEqual(lt({"type": "equation", "text": "\\(x\\)"}), "\\(\\displaystyle x\\)")
        self.assertEqual(lt({"type": "math", "text": "\\[\\frac{a}{b}\\]"}), "\\[\\frac{a}{b}\\]")   # MathPix: unchanged
        self.assertEqual(lt({"type": "text", "text": "the ratio $\\frac{a}{b}$ of"}), "the ratio $\\frac{a}{b}$ of")


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class JudgeDisplayStyleCases(unittest.TestCase):
    """end to end, both ways: a display read as a math line written $...$ pairs; inline maths in a text line stays
    text style and pairs"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-disp-")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def flagged(self, out):
        return [ln for ln in out if ln.startswith("G ") and ln.split()[8] == "1"]

    def test_display_line_typed_math(self):
        res, out = _accent_case(self.tmp.name, "disp", "$\\displaystyle \\frac{a+b}{c+d} = \\frac{x}{y}$",
                                "$\\frac{a+b}{c+d} = \\frac{x}{y}$", typ="math")
        self.assertEqual(res["glyphs"], 9, out)
        self.assertEqual(res["glyph"], 0, self.flagged(out))

    def test_inline_in_text_line(self):
        res, out = _accent_case(self.tmp.name, "inl", "The ratio $\\frac{a+b}{c+d}$ is small.",
                                "The ratio $\\frac{a+b}{c+d}$ is small.", typ="text")
        self.assertGreater(res["glyphs"], 15)
        self.assertEqual(res["glyph"], 0, self.flagged(out))


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and os.path.exists(judge.INKCMP),
                     "needs " + ", ".join(TOOLS) + " and build/inkcmp")
class JudgeRotatedGlyph(unittest.TestCase):
    """a rotated label (a plot's tick, \\rotatebox; board 0864 p4 stext dir="0 -1") read correctly pairs clean on the
    glyph route: the reading's glyph is compared turned to the page's direction and the line paired along it. Before,
    every glyph of a 90 degree label was flagged and a 180 degree one paired 3 of 16. A planted letter still flags.
    Both setters: the page's own font program and pdflatex."""
    TEXT = "Rotated label 2024"

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-rot-")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_case(self, name, angle, read, setter):
        d = os.path.join(self.tmp.name, name)
        os.makedirs(os.path.join(d, "w"))
        with open(os.path.join(d, "page.tex"), "w") as fh:
            fh.write("\\documentclass[10pt]{article}\n\\usepackage[margin=2.5cm]{geometry}\n\\usepackage{graphicx}\n"
                     "\\pagestyle{empty}\n\\begin{document}\n\\noindent\\rotatebox{%d}{\\mbox{%s}}\n\\end{document}\n"
                     % (angle, self.TEXT))
        subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                       capture_output=True, check=True)
        pdf = os.path.join(d, "page.pdf")
        cs = judge.chars(pdf, 1, 1)[0]
        x0, y0 = min(c[3] for c in cs), min(c[4] for c in cs)
        x1, y1 = max(c[5] for c in cs), max(c[6] for c in cs)
        wpt, hpt = judge.page_size(pdf, 1)
        k = 200 / 72
        doc = {"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k), "lines": [
            {"type": "text", "text": read, "region": {"top_left_x": int(x0 * k) - 2, "top_left_y": int(y0 * k) - 2,
                                                      "width": int((x1 - x0) * k) + 4,
                                                      "height": int((y1 - y0) * k) + 4}}]}]}
        lj = os.path.join(d, "r.lines.json")
        with open(lj, "w") as fh:
            json.dump(doc, fh)
        out = io.StringIO()
        res = judge.judge(pdf, 1, lj, os.path.join(d, "w"), out=out, route="glyph", setter=setter)
        return res, [ln.split() for ln in out.getvalue().splitlines() if ln.startswith("G ")]

    def test_rotated_label_pairs_clean(self):
        for angle in (90, -90, 180):
            for setter in (True, False):
                with self.subTest(angle=angle, setter=setter):
                    res, rows = self.run_case("clean%d%s" % (angle, setter), angle, self.TEXT, setter)
                    self.assertEqual((res["glyphs"], res["unpaired_A"], res["unpaired_B"]), (16, 0, 0))
                    self.assertEqual([r[2] for r in rows if r[8] == "1"], [])

    def test_planted_letter_still_flags(self):
        for setter in (True, False):
            with self.subTest(setter=setter):
                res, rows = self.run_case("plant%s" % setter, 90, self.TEXT.replace("ted", "tcd"), setter)
                self.assertEqual([(r[2], r[3]) for r in rows if r[8] == "1"], [("e", "c")])


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and os.path.exists(judge.INKCMP),
                     "needs " + ", ".join(TOOLS) + " and build/inkcmp")
class JudgeLineFamily(unittest.TestCase):
    """a line in another family than its page's (a plot's DejaVuSerif labels on a Times page, board 2312.11532 p7; a
    Utopia running head, 0864 p4) is set in that family, by the page's own font names; before, every glyph of it was
    set in Times and flagged. The page's Times line is set as before, and a planted letter still flags. The setter
    sets one font per page, so such a page goes to pdflatex whichever route was asked for."""
    LINES = [("times", "The body of the page is set in Times Roman here."),
             ("times", "Most of its glyphs are Times, as on the board pages,"),
             ("times", "so the page family is Times and the rest is a second."),
             ("put", "Proceedings of the Conference on Reading"),
             ("DejaVuSerif-TLF", "Diversity and coherence 0.15")]

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-fam-")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_case(self, name, reads, setter, page_lines=None, body_font="\\usepackage{times}"):
        d = os.path.join(self.tmp.name, name)
        os.makedirs(os.path.join(d, "w"))
        body = "\\\\\n".join(t if f == "times" else "{\\fontfamily{%s}\\selectfont %s}" % (f, t)
                             for f, t in page_lines or self.LINES)
        with open(os.path.join(d, "page.tex"), "w") as fh:
            fh.write("\\documentclass[10pt]{article}\n\\usepackage[T1]{fontenc}" + body_font + "\n"
                     "\\usepackage[margin=2.5cm]{geometry}\n\\pagestyle{empty}\n\\begin{document}\n\\noindent "
                     + body + "\n\\end{document}\n")
        subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                       capture_output=True, check=True)
        pdf = os.path.join(d, "page.pdf")
        rows = {}
        for c in judge.chars(pdf, 1, 1)[0]:
            rows.setdefault(round(c[2]), []).append(c)
        wpt, hpt = judge.page_size(pdf, 1)
        k = 200 / 72
        lines = []
        for (_, cs), read in zip(sorted(rows.items()), reads):
            x0, y0 = min(c[3] for c in cs), min(c[4] for c in cs)
            x1, y1 = max(c[5] for c in cs), max(c[6] for c in cs)
            lines.append({"type": "text", "text": read, "region": {
                "top_left_x": int(x0 * k) - 2, "top_left_y": int(y0 * k) - 2,
                "width": int((x1 - x0) * k) + 4, "height": int((y1 - y0) * k) + 4}})
        lj = os.path.join(d, "r.lines.json")
        with open(lj, "w") as fh:
            json.dump({"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k),
                                  "lines": lines}]}, fh)
        out = io.StringIO()
        res = judge.judge(pdf, 1, lj, os.path.join(d, "w"), out=out, route="glyph", setter=setter)
        return res, [ln.split() for ln in out.getvalue().splitlines() if ln.startswith("G ")]

    def test_each_line_in_its_family(self):
        for setter in (True, False):
            with self.subTest(setter=setter):
                res, rows = self.run_case("clean%s" % setter, [t for _, t in self.LINES], setter)
                self.assertEqual(res["glyphs"], sum(len(t.replace(" ", "")) for _, t in self.LINES))
                self.assertNotIn("setter", res, "a page with a second family is set by pdflatex")
                self.assertEqual([(r[1], r[2], r[11]) for r in rows if r[8] == "1"], [])

    def test_textsf_on_a_sans_line(self):
        """a reading's \\textsf on a line set in a sans family is that family: held-out lib:477e5c4130b0 p407, a
        NimbusSanL running head written \\textsf{...} on a CM page, was set in the page's \\sfdefault and flagged"""
        lines = [("times", t) for _, t in self.LINES[:3]] + [("phv", "Quaternion and Clifford Fourier")]
        reads = [t for _, t in self.LINES[:3]] + ["\\textsf{Quaternion and Clifford Fourier}"]
        res, rows = self.run_case("sf", reads, False, lines, body_font="")     # CM: its \\sfdefault is not phv
        self.assertEqual(res["glyphs"], sum(len(t.replace(" ", "")) for _, t in lines))
        self.assertEqual([(r[1], r[2], r[11]) for r in rows if r[8] == "1"], [])

    def test_planted_letter_still_flags(self):
        reads = [t for _, t in self.LINES]
        reads[3] = reads[3].replace("Conference", "Conforence")
        res, rows = self.run_case("plant", reads, False)
        self.assertEqual([(r[2], r[3]) for r in rows if r[8] == "1"], [("e", "o")])


FIXTURE_NE = os.path.join(os.path.dirname(__file__), "fixtures", "nonembedded-times.pdf")


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and os.path.exists(judge.INKCMP),
                     "needs " + ", ".join(TOOLS) + " and build/inkcmp")
class JudgeNonEmbeddedSnap(unittest.TestCase):
    """a font the page does not embed has no outline: its ink is poppler's substitute, drawn from the glyph cache at the
    floor of the device origin as a Type 3 glyph is, and the reading's glyph is placed there too (eqlists unplaced
    arxiv.1306.1660v1 p3: Times-Italic x and a flagged at solid 7 to 12 by phase, one letter at xor 21 and 140 on a
    line). Fixture: tools/make_nonembedded_fixture.py, Times-Italic "xaxa" at every quarter-pixel fraction, read
    correctly. Snapped, 0 of its 64 Times-Italic glyphs flag; placed at the exact origin, 14."""

    def flags(self):
        d = tempfile.mkdtemp(prefix="test-judge-ne-", dir=os.environ.get("TMPDIR"))
        try:
            st = judge.stext(FIXTURE_NE, "1")
            wpt, hpt = judge.page_size(FIXTURE_NE, 1)
            k = 200 / 72
            lines = []
            for blk in re.findall(r"<line [^>]*>.*?</line>", st, re.S):
                cs = [(c, [float(v) for v in q.split()]) for c, q in re.findall(r'<char c="(.*?)" quad="([^"]+)"', blk)]
                xs = [v for _, q in cs for v in q[0::2]]
                ys = [v for _, q in cs for v in q[1::2]]
                t = "".join(c for c, _ in cs).strip()
                lines.append({"type": "text", "text": "\\textit{%s}" % t if t == "xaxa" else t, "region": {
                    "top_left_x": int(min(xs) * k) - 2, "top_left_y": int(min(ys) * k) - 2,
                    "width": int((max(xs) - min(xs)) * k) + 4, "height": int((max(ys) - min(ys)) * k) + 4}})
            lj = os.path.join(d, "r.lines.json")
            with open(lj, "w") as fh:
                json.dump({"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k),
                                      "lines": lines}]}, fh)
            out = io.StringIO()
            res = judge.judge(FIXTURE_NE, 1, lj, os.path.join(d, "w"), out=out, route="glyph", setter=False)
            rows = [ln.split() for ln in out.getvalue().splitlines() if ln.startswith("G ")]
            it = [r for r in rows if r[11] == "Times-Italic"]
            return res, len(it), sum(1 for r in it if r[8] == "1")
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_snapped(self):
        res, n, flagged = self.flags()
        self.assertEqual((res["a_page_ink"], n), (res["glyphs"], 64))
        self.assertLessEqual(flagged, 2)

    def test_exact_origin_flags(self):
        """the other side: B at the exact origin (snap made the identity) flags"""
        real = judge.snap
        judge.snap = lambda side, adds, X, Y: (side, adds)
        try:
            _, _, flagged = self.flags()
        finally:
            judge.snap = real
        self.assertGreaterEqual(flagged, 8)

    def test_a_wrong_snap_costs_nothing(self):
        """where poppler drew at the exact origin, B there is scored too (lib:81173ff3c8a2 p219 rose when snapped
        alone): a snap 2 px off the ink leaves the exact placement to count, as many flags as there alone"""
        real = judge.snap
        judge.snap = lambda side, adds, X, Y: (side[:3] + (side[3] + 2, side[4] + 2), adds)
        try:
            _, n, flagged = self.flags()
        finally:
            judge.snap = real
        self.assertEqual(n, 64)
        self.assertTrue(8 <= flagged <= 20, flagged)


FIXTURE_T3 = os.path.join(os.path.dirname(__file__), "fixtures", "type3-mpl.pdf")


FIXTURE_TNR = os.path.join(os.path.dirname(__file__), "fixtures", "nonembedded-tnr.pdf")


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS + ()) and os.path.exists(judge.INKCMP),
                     "needs " + ", ".join(TOOLS) + " and build/inkcmp")
class JudgeStandInTells(unittest.TestCase):
    """in a face TeX cannot set (TimesNewRomanPSMT), a pair of two characters whose page character its glyph name
    does not confirm counted as nothing: the stand-in's ink says nothing by itself (lib_1d64dbbf9e45 p4: a planted
    1422 -> l422, solid 166, kind -). The stand-in's own glyph of the page's character, from its full TeX-tree
    program, meets the page's ink nearer than the reading's glyph does, and that tells (`stand_in_tells`). Fixture:
    tools/make_nonembedded_fixture.py's second page, "Page 1422 of the report" 4 times; the reading sets no 1 at all,
    so its subset holds none"""

    def kinds(self, misread: bool):
        d = tempfile.mkdtemp(prefix="test-judge-tnr-", dir=os.environ.get("TMPDIR"))
        real = judge.twin_strict
        judge.twin_strict = lambda t, tb, ga: False      # no glyph name confirms the page's 1 (as on the real page)
        try:
            st = judge.stext(FIXTURE_TNR, "1")
            wpt, hpt = judge.page_size(FIXTURE_TNR, 1)
            k = 200 / 72
            lines = []
            for blk in re.findall(r"<line [^>]*>.*?</line>", st, re.S):
                cs = [(c, [float(v) for v in q.split()]) for c, q in re.findall(r'<char c="(.*?)" quad="([^"]+)"', blk)]
                xs = [v for _, q in cs for v in q[0::2]]
                ys = [v for _, q in cs for v in q[1::2]]
                t = "".join(c for c, _ in cs).strip()
                lines.append({"type": "text", "text": t.replace("1422", "l422") if misread else t, "region": {
                    "top_left_x": int(min(xs) * k) - 2, "top_left_y": int(min(ys) * k) - 2,
                    "width": int((max(xs) - min(xs)) * k) + 4, "height": int((max(ys) - min(ys)) * k) + 4}})
            lj = os.path.join(d, "r.lines.json")
            with open(lj, "w") as fh:
                json.dump({"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k),
                                      "lines": lines}]}, fh)
            out = io.StringIO()
            judge.judge(FIXTURE_TNR, 1, lj, os.path.join(d, "w"), out=out, route="glyph", setter=False)
            rows = [ln.split() for ln in out.getvalue().splitlines() if ln.startswith("G ")]
            return [(r[2], r[3], r[-1]) for r in rows if r[2] != r[3] or r[-1] in ("g", "s")]
        finally:
            judge.twin_strict = real
            shutil.rmtree(d, ignore_errors=True)

    def test_a_misread_1_counts(self):
        self.assertEqual(self.kinds(True), [("1", "l", "g")] * 4)

    def test_without_the_rule_it_is_undecided(self):
        real = judge.stand_in_tells
        judge.stand_in_tells = lambda *a: False
        try:
            self.assertEqual(self.kinds(True), [("1", "l", "u")] * 4)
        finally:
            judge.stand_in_tells = real

    def test_a_right_reading_stays_clean(self):
        self.assertEqual(self.kinds(False), [])


class LetterInkUnit(unittest.TestCase):
    """a mark over letters in a font the page does not embed is the letters' own ink, and no bar, only where all three
    of `letter_ink`'s conditions hold (held-out lib:482886358b85 p1: 559 tops of letters were 559 missing bars)"""
    S = judge.S

    def setUp(self):
        S = self.S
        # as measured at 400 dpi: the first e of "Lieber", its top 15 x 4 px, 5 px over its box's
        self.top = [(x, y) for y in range(763, 767) for x in range(453, 469)]
        g = lambda ch, x0, x1: (ch, 0, 0, x0 / S, 768.2 / S, x1 / S, 800.5 / S, "Garamond", 12.0)
        self.ac = [g("e", 449.5, 474.9), g("b", 474.9, 506.0)]

    def left(self, comp=None, touch=5, ac=None, fonts=("Garamond",), drawn=()):
        out, took = judge.letter_ink([(comp or self.top, touch)], ac or self.ac, set(fonts), drawn)
        self.assertEqual(len(out) + sum(took.values()), 1, "every mark is kept or counted")
        return len(out)

    def test_the_top_of_a_letter_is_its_ink(self):
        self.assertEqual(self.left(), 0)
        self.assertEqual(judge.letter_ink([(self.top, 5)], self.ac, {"Garamond"}, [])[1], {"Garamond": 1})

    def test_an_embedded_font_keeps_its_marks(self):
        self.assertEqual(self.left(fonts=()), 1)
        self.assertEqual(self.left(fonts=("Arial",)), 1)

    def test_a_mark_free_of_the_letter_is_a_bar(self):
        self.assertEqual(self.left(touch=0), 1)

    def test_a_mark_wider_than_its_letters_is_a_bar(self):
        self.assertEqual(self.left([(x, y) for y in range(763, 767) for x in range(453, 540)]), 1)
        self.assertEqual(self.left([(x, y) for y in range(763, 767) for x in range(430, 469)]), 1)

    def test_the_reach_is_in_em(self):
        pad = judge.SUBSTITUTE_PAD * 12 * self.S                       # 10 px at 12 pt
        up = lambda n: [(x, y - n) for x, y in self.top]
        self.assertEqual(self.left(up(int(763 - 768.2 + pad))), 0)
        self.assertEqual(self.left(up(int(763 - 768.2 + pad) + 1)), 1)
        small = [c[:8] + (6.0,) for c in self.ac]
        self.assertEqual(self.left(ac=small), 1, "5 px are too many at 6 pt")

    def test_a_drawn_mark_is_a_bar(self):
        self.assertEqual(self.left(drawn=[(440, 763, 480, 766)]), 1)
        self.assertEqual(self.left(drawn=[(440, 720, 480, 730)]), 0, "drawn elsewhere")
        self.assertEqual(self.left(drawn=None), 1, "the commands are not known")

    def test_ink_commands(self):
        f = judge.ink_commands
        page = lambda body: '<page number="1">' + body + "</page>"
        at = 'transform="1 0 0 -1 0 842"'
        box = '<moveto x="72" y="770"/><lineto x="144" y="770"/><lineto x="144" y="771"/><lineto x="72" y="771"/><closepath/>'
        fill = lambda c, sp="DeviceRGB", b=box: f'<fill_path winding="nonzero" colorspace="{sp}" color="{c}" {at}>{b}</fill_path>'
        self.assertEqual([tuple(round(v) for v in q) for q in f(page(fill("0 0 0")))], [(400, 394, 800, 400)])
        self.assertEqual(f(page(fill(".898 .898 .898"))), [], "a light ground leaves no ink")
        self.assertEqual(len(f(page(fill(".5 .5 .5")))), 1)
        self.assertEqual(len(f(page(fill("1 1 1 1", "DeviceCMYK")))), 1, "no grey that is read: ink")
        self.assertEqual(len(f(page(fill("0 0 0", b=box + box)))), 2, "part by part")
        stroke = f'<stroke_path linewidth="2" colorspace="DeviceGray" color="0" {at}>{box}</stroke_path>'
        got = f(page(stroke))                                       # a frame: its sides, not what it stands round
        self.assertEqual(len(got), 4)
        self.assertEqual([round(v / self.S, 3) for v in got[0]], [71, 71, 145, 73])
        image = '<fill_image alpha="1" transform="72 0 0 1 72 100" width="1" height="1"/>'
        self.assertEqual([tuple(round(v) for v in q) for q in f(page(image))], [(400, 556, 800, 561)])
        for unknown in ("", page('<fill_shade alpha="1"/>'), page('<tile id="1"></tile>'),
                        page(f'<fill_path color="0" {at}><moveto x="1"/></fill_path>'), page("<fill_path></fill_path>")):
            self.assertIsNone(f(unknown), unknown)

    def test_not_embedded(self):
        self.assertEqual(judge.not_embedded(FIXTURE_NE, 1), {"Times-Italic", "Times-Roman"})
        self.assertEqual(judge.not_embedded(FIXTURE_T3, 1), set())


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and os.path.exists(judge.INKCMP),
                     "needs " + ", ".join(TOOLS) + " and build/inkcmp")
class JudgeBarOverUnembeddedLetter(unittest.TestCase):
    """bars drawn on the tops of letters in a font the page does not embed stay bars (coordinator, 2026-12-14): a
    fraction bar directly above its denominator's letter, and an overline on a word, both missing in the reading. Not
    here: a bar that touches a single letter and is no wider has been that letter's ink in any font since 2026-11-28
    (OWN_PAD_A)"""

    def page(self, d, name, bars):
        """one page in Times-Roman, not embedded: a word, a u over an n, body lines, and `bars` (x, y, width) in pt"""
        ops = ["BT /F1 %d Tf %s Td (%s) Tj ET" % q for q in
               [(24, "100 600", "uuvun"), (12, "200 608", "u"), (12, "200 596", "n")]
               + [(12, "60 %d" % (500 - 14 * k), "The body of this page is set in a Times face") for k in range(8)]]
        content = "\n".join(ops + ["%.3f %.3f %.3f 0.5 re f" % b for b in bars]).encode()
        objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
                b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman /Encoding /WinAnsiEncoding >>",
                b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream"]
        out, offs = b"%PDF-1.4\n", []
        for k, o in enumerate(objs, 1):
            offs.append(len(out))
            out += b"%d 0 obj\n" % k + o + b"\nendobj\n"
        x = len(out)
        out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offs)
        out += b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % x
        with open(os.path.join(d, name), "wb") as fh:
            fh.write(out)
        return os.path.join(d, name)

    def chars(self, pdf):
        return [(c, [float(v) for v in q.split()]) for c, q in
                re.findall(r'<char c="(.)" quad="([^"]+)"', judge.stext(pdf, "1"))]

    def judged(self, over, gap=0.0):
        """(rules_a, rules_missing, whether marks were taken for letters) with a bar `gap` pt over the tallest of the
        letters `over` picks, as wide as they are"""
        d = tempfile.mkdtemp(prefix="test-judge-bar-", dir=os.environ.get("TMPDIR"))
        try:
            cs = self.chars(self.page(d, "plain.pdf", []))
            under = [q for c, q in cs if over(c, q)]
            x0, x1, top = min(q[0] for q in under), max(q[2] for q in under), min(q[1] for q in under)
            pdf = self.page(d, "bar.pdf", [(x0, 792 - top + gap, x1 - x0)])
            k, lines = 200 / 72, []
            for text, pick in [("uuvun", lambda q: 99 < q[0] < 190 and q[5] < 250), ("u n", lambda q: 199 < q[0] < 210 and q[5] < 250)]:
                b = [q for _, q in cs if pick(q)]
                box = [min(q[0] for q in b), min(q[1] for q in b), max(q[2] for q in b), max(q[5] for q in b)]
                lines.append({"type": "text", "text": text, "region": {
                    "top_left_x": int(box[0] * k) - 2, "top_left_y": int(box[1] * k) - 4,
                    "width": int((box[2] - box[0]) * k) + 5, "height": int((box[3] - box[1]) * k) + 7}})
            with open(os.path.join(d, "r.lines.json"), "w") as fh:
                json.dump({"pages": [{"page": 1, "page_width": 1700, "page_height": 2200, "lines": lines}]}, fh)
            out = io.StringIO()
            res = judge.judge(pdf, 1, os.path.join(d, "r.lines.json"), os.path.join(d, "w"), out=out, route="glyph",
                              setter=False)
            return res["rules_a"], res["rules_missing"], out.getvalue().count("# letter ink")
        finally:
            shutil.rmtree(d, ignore_errors=True)

    WORD = staticmethod(lambda c, q: 99 < q[0] < 190 and q[5] < 250)
    BELOW = staticmethod(lambda c, q: c == "n" and 199 < q[0] < 210 and q[5] < 250)

    def test_an_overline_on_a_word(self):
        """it rests on the n, 1 px taller than the others, which are near enough to be letters whose tops it could be"""
        self.assertEqual(self.judged(self.WORD), (1, 1, 0))

    def test_a_fraction_bar_over_its_denominator(self):
        self.assertEqual(self.judged(self.BELOW, 0.5), (1, 1, 0))

    def test_only_the_drawing_command_tells(self):
        """the overline with the page's commands not looked at: it would be taken for the letters' tops"""
        real = judge.ink_commands
        judge.ink_commands = lambda text: []
        try:
            self.assertEqual(self.judged(self.WORD), (0, 0, 1))
        finally:
            judge.ink_commands = real


class LegacyItalicUnit(unittest.TestCase):
    """an older newtxmath[libertine]'s maths letters (LinLibertineI, 5, 7) against today's LibertineMathMI: one letter
    in faces that differ only by the maths mark, at one size, is no finding; a wrong letter in that face is
    (coordinator, 2026-12-08; eqlists 2006.07859 p18: v flagged at solid 124 to 138 on right readings)"""

    def test_same_letter_same_face(self):
        self.assertTrue(judge.legacy_italic("v", "v", "i", "xi", "AB+LinLibertineI", 8.97, 8.97))
        self.assertTrue(judge.legacy_italic("i", "i", "i", "xi", "LinLibertineI7", 7.27, 7.27))
        self.assertTrue(judge.legacy_italic("&#x3b3;", "&#x3b3;", "i", "xi", "LinLibertineI", 8.97, 9.2))

    def test_a_wrong_letter_still_fails(self):
        self.assertFalse(judge.legacy_italic("v", "w", "i", "xi", "LinLibertineI", 8.97, 8.97))

    def test_only_that_face(self):
        self.assertFalse(judge.legacy_italic("v", "v", "i", "xi", "LinLibertineTI", 8.97, 8.97))
        self.assertFalse(judge.legacy_italic("v", "v", "i", "xi", "URWPalladioL-Ital", 8.97, 8.97))

    def test_another_face_or_size_still_fails(self):
        self.assertFalse(judge.legacy_italic("v", "v", "i", "x", "LinLibertineI", 8.97, 8.97), "upright")
        self.assertFalse(judge.legacy_italic("v", "v", "i", "xbi", "LinLibertineI", 8.97, 8.97), "bold")
        self.assertFalse(judge.legacy_italic("v", "v", "i", "xi", "LinLibertineI", 6.97, 8.97), "a script as base")
        self.assertFalse(judge.legacy_italic("1", "1", "i", "xi", "LinLibertineI", 8.97, 8.97), "not a letter")


class StandInTellsUnit(unittest.TestCase):
    """the rule's arithmetic: the stand-in's page character at most half the reading glyph's solid and THRESHOLD
    below it; never for one character, a face TeX can set, or a case pair (`same_letter`)"""

    def test_nearer_tells(self):
        self.assertEqual(judge.stand_in_tells((287, 166, 287), [("stand", 0)], "1", "l", "TimesNewRomanPSMT"), 1)
        # and the other way round: the page's layer says D where its ink is the reading's =
        self.assertEqual(judge.stand_in_tells((90, 20, 60), [("stand", 400)], "D", "=", "MT2SYT"), -1)
        self.assertEqual(judge.stand_in_tells((90, 60, 60), [("stand", 100)], "5", "8", "MT2MIT"), 0, "not clear")

    def test_not_nearer_by_half(self):
        self.assertFalse(judge.stand_in_tells((287, 166, 287), [("stand", 84)], "1", "l", "TimesNewRomanPSMT"))

    def test_not_by_threshold(self):
        self.assertFalse(judge.stand_in_tells((10, 6, 10), [("stand", 0)], "1", "l", "TimesNewRomanPSMT"))

    def test_no_stand_in(self):
        self.assertFalse(judge.stand_in_tells((287, 166, 287), [], "1", "l", "TimesNewRomanPSMT"))

    def test_settable_face(self):
        self.assertFalse(judge.stand_in_tells((287, 166, 287), [("stand", 0)], "1", "l", "CMR10"))

    def test_same_character(self):
        self.assertFalse(judge.stand_in_tells((287, 166, 287), [("stand", 0)], "l", "l", "TimesNewRomanPSMT"))


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS + ("pdffonts",)) and os.path.exists(judge.INKCMP),
                     "needs " + ", ".join(TOOLS) + ", pdffonts and build/inkcmp")
class JudgeType3Snap(unittest.TestCase):
    """poppler draws a Type 3 glyph from its glyph cache at the floor of the device origin, so the page's ink of it
    sits up to a pixel from where the outline's exact origin puts it (board 2312.11532 p7: matplotlib's DejaVuSerif
    labels, rotated and upright, B 0.4-1.25 px off). The judge places the reading's glyph there too. Fixture: a
    matplotlib page (tools/make_type3_fixture.py), DejaVuSerif "Divers" at every quarter-pixel fraction of origin,
    upright and rotated, read correctly. Snapped, 4 of its 192 DejaVuSerif glyphs flag (outline differences between
    TeX's DejaVuSerif and matplotlib's); placed at the exact origin, 46."""

    def flags(self):
        d = tempfile.mkdtemp(prefix="test-judge-t3-", dir=os.environ.get("TMPDIR"))
        try:
            st = judge.stext(FIXTURE_T3, "1")
            wpt, hpt = judge.page_size(FIXTURE_T3, 1)
            k = 200 / 72
            lines = []
            for blk in re.findall(r"<line [^>]*>.*?</line>", st, re.S):
                cs = [(c, [float(v) for v in q.split()]) for c, q in re.findall(r'<char c="(.*?)" quad="([^"]+)"', blk)]
                xs = [v for _, q in cs for v in q[0::2]]
                ys = [v for _, q in cs for v in q[1::2]]
                lines.append({"type": "text", "text": "".join(c for c, _ in cs).strip(), "region": {
                    "top_left_x": int(min(xs) * k) - 2, "top_left_y": int(min(ys) * k) - 2,
                    "width": int((max(xs) - min(xs)) * k) + 4, "height": int((max(ys) - min(ys)) * k) + 4}})
            lj = os.path.join(d, "r.lines.json")
            with open(lj, "w") as fh:
                json.dump({"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k),
                                      "lines": lines}]}, fh)
            out = io.StringIO()
            res = judge.judge(FIXTURE_T3, 1, lj, os.path.join(d, "w"), out=out, route="glyph", setter=False)
            rows = [ln.split() for ln in out.getvalue().splitlines() if ln.startswith("G ")]
            return res, sum(1 for r in rows if r[11] == "DejaVuSerif"), \
                sum(1 for r in rows if r[11] == "DejaVuSerif" and r[8] == "1")
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_type3_names(self):
        self.assertEqual(judge.type3_names(FIXTURE_T3, 1), {"DejaVuSerif", "NimbusRoman-Regular"})

    def test_snapped(self):
        res, n, flagged = self.flags()
        self.assertEqual((res["glyphs"], res["a_page_ink"], n), (552, 552, 192))
        self.assertLessEqual(flagged, 4)

    def test_exact_origin_flags(self):
        """the other side: B at the exact origin (snap made the identity) flags ten times as many"""
        real = judge.snap
        judge.snap = lambda side, adds, X, Y: (side, adds)
        try:
            _, _, flagged = self.flags()
        finally:
            judge.snap = real
        self.assertGreaterEqual(flagged, 40)


@unittest.skipUnless(shutil.which("pdflatex") and shutil.which("mutool"), "needs pdflatex and mutool")
class JudgeFontPrologue(unittest.TestCase):
    """pdfTeX writes one font object per TFM with /Widths from the size the document first set it at (one decimal:
    SFRM1000's v is 527.7 at 10 pt, 527.6 at 10.4 pt), and poppler draws by them: a page's snippet moved with the
    jobs set before it in a batch (board, reversed order: 10 of 49 judge.out 1 px apart). compile_group's first page
    sets every TFM at its design size, so a page's widths are the same alone, after a 10.4 pt page and before it."""

    @staticmethod
    def widths(pdf, page):
        out = {}
        res = subprocess.run(["mutool", "show", pdf, "pages/%d/Resources/Font" % page], capture_output=True,
                             text=True).stdout
        for o in re.findall(r"/F\d+ (\d+) 0 R", res):
            d = subprocess.run(["mutool", "show", pdf, o], capture_output=True, text=True).stdout
            w = re.search(r"/Widths (\d+) 0 R", d)
            if w:
                body = subprocess.run(["mutool", "show", pdf, w[1]], capture_output=True, text=True).stdout
                out[re.search(r"/BaseFont /\w+\+(\S+)", d)[1]] = body.split("\n", 1)[1]
        return out

    def test_widths_do_not_depend_on_the_group(self):
        bp = 72 / 72.27
        ten, big = (["kqvxy However"], [10 * bp]), (["kqvxy However"], [10.4 * bp])
        got, runs, real = {}, [], judge.subprocess.run
        judge.subprocess.run = lambda args, *a, **k: (runs.append(args[0]) or real(args, *a, **k))
        try:
            with tempfile.TemporaryDirectory(prefix="test-judge-prologue-") as d:
                for tag, jobs, at in (("alone", [ten], 0), ("after", [big, ten], 1), ("before", [ten, big], 0)):
                    wd = os.path.join(d, tag)
                    os.makedirs(wd)
                    pdf, res = judge.compile_group(jobs, "", wd)
                    got[tag] = self.widths(pdf, res[at][2] + 1)
        finally:
            judge.subprocess.run = real
        self.assertEqual(runs.count("pdflatex"), 3, "the fonts' page is each group's own run's (judge.HOLD)")
        self.assertIn("SFRM1000", got["alone"])
        self.assertEqual(got["after"], got["alone"])
        self.assertEqual(got["before"], got["alone"])


    def test_a_font_loaded_without_a_size_is_noted(self):
        # judge.HOLD notes each TFM by its external name: lmodern's lmex10 is loaded with no "at <size>", and the
        # first HOLD stripped the size by a space it then never found (board batch of 2026-12-22, group 13: 127 TeX
        # errors, lines set aside)
        with tempfile.TemporaryDirectory(prefix="test-judge-prologue-nosize-") as d:
            pdf, res = judge.compile_group([(["$\\sum_i x_i$"], [10 * 72 / 72.27])], "\\usepackage{lmodern}", d)
            with open(os.path.join(d, "lines.log"), encoding="utf-8", errors="replace") as fh:
                log = fh.read()
            self.assertIn("External font `lmex10' loaded", log, "the fixture: a font named without a size")
            self.assertEqual((res[0][0], [ln for ln in log.splitlines() if ln.startswith("!")]), ({}, []))
            self.assertIn("lmmathextension10", subprocess.run(["pdffonts", "-f", "1", "-l", "1", pdf], capture_output=True,
                                                   text=True).stdout.lower(), "on the fonts' page")

class JudgeRuleOverPageMaths(unittest.TestCase):
    """rule_ink on a MathTime page (board18 lib:c57ac038ae5f p293, L5 d/dalpha and L27 r/r): the reading's \\frac bar is
    drawn, but the judge sets MathTime maths with mathptmx (NimbusRomNo9L-ReguItal, StandardSymL), which no MATHFONT
    entry names, so the bar was not "over maths" on the reading's side and the page's bar read MISSING. A rendered
    glyph whose page partner is a maths glyph is maths. Sizes from that page at 400 dpi: page bar 50 x 4 px (L5),
    rendered bar 55 x 3 px."""

    W, H = 400, 200

    def draw(self, rects):
        img = bytearray(b"\xff" * self.W * self.H)
        for x0, y0, x1, y1 in rects:
            for y in range(y0, y1):
                img[y * self.W + x0:y * self.W + x1] = b"\x00" * (x1 - x0)
        return bytes(img)

    def run_rules(self, font_a, font_b, taller=0):
        """taller: the rendered numerator's ink and own quad reach that many px above its page partner's quad (p293
        L4/L5: StandardSymL's alpha top at y32 where MathTime's quad, mapped back, starts at y36)"""
        S = judge.S
        num, den, bar_a, bar_b = (160, 40, 190, 90), (160, 110, 195, 150), (150, 97, 200, 101), (148, 98, 203, 101)
        num_b = (num[0], num[1] - taller, num[2], num[3])
        # the rendered ink: its body, and over it a 14 x 3 cap that meets the body along 7 px (p293: touch 7 of 42)
        ink_b = [num] if not taller else [(160, 39, 175, 90), (175, 40, 190, 90), (168, 36, 182, 39)]
        def ch(cid, q, font):
            return (cid, q[0] / S, q[3] / S, q[0] / S, q[1] / S, q[2] / S, q[3] / S, font, 9.96)
        ca = [ch("a", num, font_a), ch("b", den, font_a)]
        cb = [ch("a", num_b, font_b), ch("b", den, font_b)]
        acrop = (self.W, self.H, self.draw([num, den, bar_a]), 0, 0)
        bpage = (self.W, self.H, self.draw(ink_b + [den, bar_b]))
        res, out = collections.Counter(), io.StringIO()
        judge.rule_ink(5, (100, 30, 300, 160), ca, cb, list(zip(ca, cb)), acrop, bpage, res, out, up=1)
        return res

    def test_bar_over_page_maths_is_found(self):
        res = self.run_rules("QtxpctLqshvdMTMI", "StandardSymL-Slant_167")
        self.assertEqual((res["rules_a"], res["rules_missing"], res["rules_invented"]), (1, 0, 0))

    def test_bar_over_text_on_both_sides_stays_out(self):
        res = self.run_rules("HffcmrYvygwvTimes-Roman", "NimbusRomNo9L-Regu")
        self.assertEqual((res["rules_a"], res["rules_missing"], res["rules_invented"]), (0, 0, 0))

    def test_rendered_glyph_top_past_its_partner_quad_is_not_a_rule(self):
        res = self.run_rules("QtxpctLqshvdMTMI", "StandardSymL-Slant_167", taller=4)
        self.assertEqual((res["rules_a"], res["rules_missing"], res["rules_invented"]), (1, 0, 0))

    def test_bar_over_maths_on_both_sides_is_found(self):
        res = self.run_rules("CMMI10", "CMMI10")
        self.assertEqual((res["rules_a"], res["rules_missing"], res["rules_invented"]), (1, 0, 0))


class JudgeRuleRow(unittest.TestCase):
    """a rendered bar moves with the row it belongs to: a display's rows stand apart on the page as the page set them,
    not as the reading's snippet does"""
    W, H = 400, 260
    draw = JudgeRuleOverPageMaths.draw

    def glyphs(self, rows):
        """(text, x, baseline) in px, each letter 20 px wide and high"""
        S = judge.S
        return [(t, (x + 22 * k) / S, y / S, (x + 22 * k) / S, (y - 20) / S, (x + 22 * k + 20) / S, y / S, "CMMI10", 9.96)
                for text, x, y in rows for k, t in enumerate(text)]

    def rules(self, ca, cb, rects_a, rects_b):
        res, out = collections.Counter(), io.StringIO()
        judge.rule_ink(0, (10, 10, 390, 250), ca, cb, list(zip(ca, cb)), (self.W, self.H, self.draw(rects_a), 0, 0),
                       (self.W, self.H, self.draw(rects_b)), res, out, up=1, display=True)
        return res["rules_a"], res["rules_missing"], res["rules_invented"]

    def test_an_overline_moves_with_the_row_its_letters_stand_on(self):
        # board 1511.08771 p2709: 55 glyphs beside the bar in its row, 56 in the next, the page's rows 16 px closer
        # the second row's bar stands over tall letters, nearer the first row's baseline than its own
        bar1, bar2 = (40, 52, 82, 55), lambda d: (40, 118 - d, 82, 121 - d)
        page = lambda a, b: self.glyphs([("ab", 40, 80), (a, 120, 80), ("cd", 40, 156), (b, 120, 156)])
        read = lambda a, b: self.glyphs([("ab", 40, 80), (a, 120, 80), ("cd", 40, 172), (b, 120, 172)])
        for a, b in (("efg", "hijk"), ("efgh", "ijk")):                 # the bar's row the shorter one, and the longer
            self.assertEqual(self.rules(page(a, b), read(a, b), [bar1], [bar1]), (1, 0, 0), (a, b))
            self.assertEqual(self.rules(page(a, b), read(a, b), [bar2(16)], [bar2(0)]), (1, 0, 0), (a, b))
            # a bar the page draws 12 px from its row's place stays a finding
            self.assertEqual(self.rules(page(a, b), read(a, b), [bar2(28)], [bar2(0)]), (1, 1, 1), (a, b))

    def test_tall_fences_are_no_row_of_letters(self):
        # held-out lib:b5bb54d3f554 p163, -2(\\frac{1}{2})+1(\\frac{1}{4})+..: the fences' origins level with the
        # denominators, and paired 30 px off; the bars moved with them
        text = lambda d: [("M=x", 20, 100 + d), ("+1", 160, 100 + d), ("1", 100, 78 + d), ("2", 100, 132 + d)]
        page = self.glyphs(text(0) + [(t, x, 162) for t, x in (("(", 350), ("(", 300), (")", 325))])
        read = self.glyphs(text(0) + [(t, x, 132) for t, x in (("(", 350), ("(", 300), (")", 325))])
        bar = (98, 88, 124, 91)
        self.assertEqual(self.rules(page, read, [bar], [bar]), (1, 0, 0))
        # nor is one letter a row: a subscript alone, level with the denominator and paired 8 px off
        one = lambda y: self.glyphs([("i", 350, y)])
        self.assertEqual(self.rules(self.glyphs(text(0)) + one(140), self.glyphs(text(0)) + one(132), [bar], [bar]), (1, 0, 0))
        # a fence under the bar itself is no letter either
        under = lambda y: [("(", 102, y)]
        self.assertEqual(self.rules(page + self.glyphs(under(162)), read + self.glyphs(under(131)), [bar], [bar]), (1, 0, 0))

    def test_no_hung_glyph_is_a_letter_beside_a_fraction(self):
        # the whole class, not only ( and ): three of one kind beside \\frac{1}{2}, level with the denominator and
        # paired 30 px off. mutool writes some as entities; a piece with no character is told by its extension font
        text = [("M=x", 20, 100), ("+1", 160, 100), ("1", 100, 78), ("2", 100, 132)]
        bar = (98, 88, 124, 91)

        def three(ch, font, y):
            return [g[:7] + (font, g[8]) for x in (300, 325, 350) for g in self.glyphs([([ch], x, y)])]
        for ch, font in (("[", "CMR10"), ("]", "CMR10"), ("{", "CMSY10"), ("}", "CMSY10"), ("|", "CMSY10"),
                         ("&#x2016;", "CMSY10"), ("&#x27e8;", "CMSY10"), ("&#x230a;", "CMSY10"),
                         ("&#x2309;", "CMSY10"), ("&#x221a;", "CMSY10"), ("&#x2211;", "STIXGeneral"),
                         ("\u2211", "CMEX10"), ("&#x220f;", "MTSY"), ("&#x222b;", "KaTeX_Size2"),
                         ("&#x239b;", "STIXSizeOneSym"), ("\ufffd", "ABCDEF+CMEX10")):
            with self.subTest(ch=ch, font=font):
                page, read = self.glyphs(text) + three(ch, font, 162), self.glyphs(text) + three(ch, font, 132)
                self.assertEqual(self.rules(page, read, [bar], [bar]), (1, 0, 0))
        # more of them in the line than letters, level with nothing under the bar: the letters' row still carries it
        page = self.glyphs(text) + three("[", "CMR10", 182) + three("]", "CMR10", 182)
        read = self.glyphs(text) + three("[", "CMR10", 152) + three("]", "CMR10", 152)
        self.assertEqual(self.rules(page, read, [bar], [bar]), (1, 0, 0))

    def test_a_fence_among_letters_counts_for_their_row(self):
        # held-out lib:a5bfafbb1e44 p8, \\psi_{so}(\\theta)=\\psi_{si}(\\theta)\\rho^{\\frac{L\\tan\\theta}{D}}: 7 glyphs on the line, 3 of
        # them letters, and 4 letters in the subscripts, which the page sets 8 px lower than the reading
        line = [("(t)=(t)", 20, 100), ("L", 300, 60), ("D", 300, 92)]
        bar = (298, 68, 324, 71)
        page, read = self.glyphs(line + [("sosi", 200, 118)]), self.glyphs(line + [("sosi", 200, 110)])
        self.assertEqual(self.rules(page, read, [bar], [bar]), (1, 0, 0))
        # nested, \\frac{f(\\frac{a}{b})}{xyz}: the numerator's row is f( ), one letter and two fences; the denominator's moves by 8
        outer, inner = (36, 120, 190, 123), (84, 92, 108, 95)
        num, den = lambda y: [("f(", 40, y), (")", 112, y)], lambda y: [("xy", 38, y), ("z", 130, y)]
        main = [("=uvw", 220, 128)]
        page, read = self.glyphs(main + num(100) + den(152)), self.glyphs(main + num(100) + den(144))
        self.assertEqual(self.rules(page, read, [outer, inner], [outer, inner]), (2, 0, 0))

    def test_a_bar_of_one_row_encloses_none_of_another(self):
        # T1 arxiv.1812.09961 p21: \\sqrt[n]{..} in the first row, 2^{-\\frac{1}{n}..} in the second, which the page sets
        # 10 px lower. Told by x alone the root's bar enclosed the exponent's fraction
        one, two = lambda y: [("PP=", 20, y), ("abcdef", 120, y)], lambda y: [("=2", 64, y), ("--", 120, y - 30), ("gh", 220, y - 30)]
        num, den = lambda y: [("1", 172, y - 48)], lambda y: [("n", 172, y - 22)]
        page = self.glyphs(one(80) + two(210) + num(210) + den(210))
        read = self.glyphs(one(80) + two(200) + num(200) + den(200))
        root, small = (116, 50, 260, 53), lambda d: (170, 154 + d, 194, 156 + d)
        self.assertEqual(self.rules(page, read, [root, small(10)], [root, small(0)]), (2, 0, 0))
        self.assertEqual(self.rules(page, read, [root], [root, small(0)]), (1, 0, 1))      # one the page lacks
        # top level in its own row: it goes with the commonest row there, not with the nearest, a script 6 px lower
        st = lambda y: self.glyphs([("st", 196, y)])
        self.assertEqual(self.rules(page + st(182), read + st(166), [root, small(10)], [root, small(0)]), (2, 0, 0))

    def test_the_rows_of_a_snippet(self):
        box = lambda x, y, w=20, h=20: (x, y - h, x + w, y)
        # two rows, an overline of the second and an underline of the first
        rows, at = judge.snippet_rows([box(40, 60), box(90, 60), box(40, 106), box(90, 106)],
                                      [(88, 112, 74), (38, 62, 66)])
        self.assertEqual((rows[0] == rows[1], rows[2] == rows[3], rows[0] == rows[2]), (True, True, False))
        self.assertEqual(at, [rows[2], rows[0]])
        # one letter alone in the row above, over the bar, is no numerator where the row below reaches past the bar
        rows, at = judge.snippet_rows([box(40, 60), box(40, 106), box(90, 106)], [(38, 62, 80)])
        self.assertEqual((rows[0] == rows[1], at), (False, [rows[1]]))
        # \\frac{a}{b}+\\frac{c}{d}: three heights, one row, though no numerator touches the sign's height
        rows, at = judge.snippet_rows([box(40, 40), box(140, 40), box(40, 110), box(140, 110), box(90, 72, 20, 4)],
                                      [(38, 62, 68), (138, 162, 69)])
        self.assertEqual((len(set(rows)), set(at)), (1, set(rows)))
        # a row above that reaches past the bar is no numerator
        rows, at = judge.snippet_rows([box(40, 40), box(200, 40), box(40, 110)], [(38, 62, 80)])
        self.assertEqual((rows[0] == rows[1], rows[0] == rows[2], at), (True, False, [rows[2]]))
        # nor is one farther off than a numerator stands
        rows, at = judge.snippet_rows([box(40, 40), box(40, 180)], [(38, 62, 150)])
        self.assertEqual((rows[0] == rows[1], at), (False, [rows[1]]))
        self.assertEqual(judge.snippet_rows([box(40, 40)], []), ([0], []))

    def test_a_lone_fence_is_no_row(self):
        # held-out lib:f0f0b38843de p2: \\frac{\\Gamma(\\frac{n+1}{2})}{..}, the one glyph beside the inner bar a ) that
        # was paired with the denominator's
        outer, inner = (40, 120, 150, 123), (62, 72, 104, 75)
        row = [("=xyz", 200, 130)]
        ca = self.glyphs(row + [(")", 110, 150)])
        cb = self.glyphs(row + [(")", 110, 82)])
        self.assertEqual(self.rules(ca, cb, [outer, inner], [outer, inner]), (2, 0, 0))
        # nor are two of them
        two = lambda y: self.glyphs(row + [(")", 110, y), ("]", 128, y)])
        self.assertEqual(self.rules(two(150), two(82), [outer, inner], [outer, inner]), (2, 0, 0))
        # a letter there is the numerator's own row, and the bar goes with it
        ca, cb = self.glyphs(row + [("n", 110, 98)]), self.glyphs(row + [("n", 110, 82)])
        self.assertEqual(self.rules(ca, cb, [outer, (62, 88, 104, 91)], [outer, inner]), (2, 0, 0))


class JudgeRulePhase(unittest.TestCase):
    """a limit that falls on the two sides of a part of a pixel is no finding (eqlists, 2026-12-12: two T1 records,
    exact on 5adaad0, red on 88d0722, whose snippet stood 0.6 px elsewhere on the raster). What neither side has at that
    place stays one"""
    W, H = 400, 200
    draw = JudgeRuleOverPageMaths.draw

    def rules(self, ca, cb, rect_a, rect_b, a_page=None, a_seen=None):
        acrop = (self.W, self.H, self.draw(rect_a), 0, 0)
        res, out = collections.Counter(), io.StringIO()
        judge.rule_ink(0, (10, 10, 390, 190), ca, cb, list(zip(ca, cb)), acrop, (self.W, self.H, self.draw(rect_b)),
                       res, out, up=1, display=True, a_page=a_page, a_seen=a_seen)
        return res["rules_a"], res["rules_missing"], res["rules_invented"]

    def test_an_underbraces_arm_six_rows_on_one_side_and_seven_on_the_other(self):
        # arxiv.2605.30882v1 p8: the arm 282 px long, 1053..1059 rendered, a row more on the page
        S = judge.S
        c = [("a", 60 / S, 90 / S, 60 / S, 50 / S, 90 / S, 90 / S, "CMMI10", 9.96)]
        six, seven, thick = (50, 120, 332, 126), (50, 120, 332, 127), (50, 117, 332, 129)
        self.assertEqual(self.rules(c, c, [seven], [six]), (0, 0, 0))
        self.assertEqual(self.rules(c, c, [six], [seven]), (1, 0, 0))
        self.assertEqual(self.rules(c, c, [six], [six]), (1, 0, 0))
        # beside a bar both sides take for one: the stroke is in no list of bars, and still has a row (held-out
        # lib:a9db7ec66ffd p2, where the judge broke off)
        other = (50, 40, 110, 43)
        self.assertEqual(self.rules(c, c, [six, other], [seven, other]), (2, 0, 0))
        self.assertEqual(self.rules(c, c, [six, other], [other]), (2, 1, 0))
        self.assertEqual(self.rules(c, c, [], [six]), (0, 0, 1))                    # nothing there: invented, missing
        self.assertEqual(self.rules(c, c, [six], []), (1, 1, 0))
        self.assertEqual(self.rules(c, c, [thick], [six]), (0, 0, 1))               # a 12 px beam is no rule's stroke
        self.assertEqual(self.rules(c, c, [(50, 140, 332, 147)], [six]), (0, 0, 1))  # a stroke, elsewhere

    def test_a_fraction_bar_one_side_takes_for_maths(self):
        # arxiv.2310.10631v3 p4: \\frac{1}{1-\\frac{1}{j}}, the j 43 px under the bar at 1.5 of its height (28.8 px)
        S = judge.S
        def glyphs(d):
            q = [("1", 125, 49, 151, 83, "CMR9", 8.97), ("1", 77, 118, 103, 152, "CMR9", 8.97),
                 ("j", 172, 146.1, 190, 174.9, "CMMI6", 5.98)]
            return [(t, x0 / S, (y1 + d) / S, x0 / S, (y0 + d) / S, x1 / S, (y1 + d) / S, f, z)
                    for t, x0, y0, x1, y1, f, z in q]
        bar = (77, 101, 199, 103)
        comp = [(x, y) for y in range(101, 103) for x in range(77, 199)]
        ca, cb = glyphs(0), glyphs(0.3)
        self.assertEqual(len(judge.page_rules([(comp, 0)], ca)), 1)
        self.assertEqual(judge.page_rules([(comp, 0)], cb), [])                     # the rendered side alone says no
        self.assertEqual(self.rules(ca, cb, [bar], [bar], a_page=[comp], a_seen=[bar]), (1, 0, 0))
        self.assertEqual(self.rules(ca, cb, [bar], [], a_page=[comp], a_seen=[bar]), (1, 1, 0))
        # and the other way round: the rendered side takes the bar, the page has it as a stroke only
        self.assertEqual(self.rules(cb, ca, [bar], [bar], a_page=[], a_seen=[bar]), (0, 0, 0))
        self.assertEqual(self.rules(cb, ca, [], [bar], a_page=[], a_seen=[]), (0, 0, 1))
        # only that very stroke: not one of half the length (an \\overline over one letter of two), one 3 px longer, the
        # next row's, or one of another thickness
        for other in ((77, 101, 138, 103), (138, 101, 199, 103), (77, 101, 202, 103), (74, 101, 199, 103),
                      (77, 106, 199, 108), (77, 96, 199, 98), (77, 98, 199, 103)):
            self.assertEqual(self.rules(cb, ca, [other], [bar], a_page=[], a_seen=[other]), (0, 0, 1), other)
            self.assertEqual(self.rules(ca, cb, [bar], [other], a_page=[comp], a_seen=[bar])[:2], (1, 1), other)

    def test_a_glyphs_own_stroke_is_no_witness(self):
        # the page's bar is missing in the reading, which has a minus, or a letter's own stroke, at that very place
        S = judge.S
        g = lambda t, x0, y0, x1, y1, f: (t, x0 / S, y1 / S, x0 / S, y0 / S, x1 / S, y1 / S, f, 9.96)
        bar = (100, 101, 160, 104)
        comp = [(x, y) for y in range(101, 104) for x in range(100, 160)]
        ca = [g("x", 110, 50, 150, 90, "CMMI10")]
        for sign in (g("\u2212", 100, 90, 160, 115, "CMSY10"), g("\u2212", 100, 99, 160, 101, "CMSY10"),
                     g("z", 98, 60, 162, 101, "CMMI10")):
            cb = ca + [sign]
            acrop = (self.W, self.H, self.draw([bar]), 0, 0)
            ink = [bar] if sign[0] != "z" else [(100, 61, 160, 64), (128, 64, 132, 101), bar]
            res = collections.Counter()
            judge.rule_ink(0, (10, 10, 390, 190), ca, cb, list(zip(ca, ca)), acrop, (self.W, self.H, self.draw(ink)),
                           res, io.StringIO(), up=1, display=True, a_page=[comp], a_seen=[bar])
            self.assertEqual((res["rules_a"], res["rules_missing"], res["rules_invented"]), (1, 1, 0), sign)

    def test_a_rendered_rule_has_one_place(self):
        # after held-out lib:f0f0b38843de p2, \\frac{\\Gamma(\\frac{n+1}{2})}{..}: the inner bar goes with its numerator's row,
        # here two letters, 15 px low. Seen a second time as a mere stroke it went with its own n+1, to the page's
        # bar: there it explained that one too, and stayed invented 15 px below
        S = judge.S
        g = lambda t, x0, y0, y1, d, f="CMMI10": (t, x0 / S, (y1 + d) / S, x0 / S, (y0 + d) / S, (x0 + 20) / S, (y1 + d) / S, f, 9.96)
        row = lambda d, a, b: [g(a, 60, 40, 80, d, "CMR10"), g(b, 260, 40, 80, d, "CMR10"), g("n", 110, 30, 55, 0),
                               g("1", 160, 30, 55, 0, "CMR7"), g("x", 100, 110, 140, 0), g("y", 150, 110, 140, 0),
                               g("z", 200, 110, 140, 0)]
        page = lambda d: row(d, "a", "b")
        ca, cb = page(15), page(0)
        outer, inner = (50, 100, 300, 103), (100, 60, 200, 63)
        self.assertEqual(self.rules(ca, cb, [outer, inner], [outer, inner]), (2, 1, 1))
        self.assertEqual(self.rules(page(0), cb, [outer, inner], [outer, inner]), (2, 0, 0))
        # two bars of the page, equally long, 15 px apart, and one in the reading: one of the two is missing. Each was
        # explained by the same rendered bar, once in each of its places, and the reading came out exact (eqlists)
        two = [outer, inner, (100, 75, 200, 78)]
        self.assertEqual(self.rules(ca, cb, two, [outer, inner]), (3, 1, 0))
        # p2 itself: parentheses alone are no row (`hung`). The bar stands over its n+1 on both sides, and only the
        # parentheses are 15 px off; until 2026-12-13 the bar moved with them and was two false findings
        self.assertEqual(self.rules(row(15, "(", ")"), row(0, "(", ")"), [outer, inner], [outer, inner]), (2, 0, 0))
        self.assertEqual(self.rules(row(15, "(", ")"), row(0, "(", ")"), two, [outer, inner]), (3, 1, 0))


class JudgeMathTimeWildcards(unittest.TestCase):
    """MathTime Pro 2: the page's text is a glyph's code as a letter (D for =, . for (, ; for ,), so its glyphs are
    wildcards for identity: aligned with the reading's glyphs whatever their character, and judged by shape against
    the judge's own candidate symbols (Computer Modern). A code proven by shape and by a formula on a page is read by
    MT2_CODES instead (2026-12-14), never by what a reader made of it. Sizes: a 10 pt line at
    400 dpi (an em of 55.6 px); the shapes are inkcmp glyphs' own numbers."""

    @staticmethod
    def g(t, x, font, y=100.0, w=5.0, h=7.0):
        return (t, x, y, x, y - h, x + w, y, font, 10.0)

    def test_a_line_with_wildcards_is_aligned_whatever_their_characters(self):
        mt = "AIFOKJ+MT2MIT"
        page = [self.g(c, 10.0 + 6 * k, mt) for k, c in enumerate(".q;2/")]          # (q,2) as MT2 codes
        read = [self.g(c, 10.0 + 6 * k, "CMMI10") for k, c in enumerate("(q,2)+")]
        pairs, ua, ub = judge.sequence_pairs(page, read)
        self.assertEqual([(a[0], b[0]) for a, b in pairs][:4], [(".", "("), ("q", "q"), (";", ","), ("2", "2")])
        # order alone ties the last wildcard between ) and +: place settles it (`wildcards`)
        pairs, ua, ub = judge.wildcards(pairs, ua, ub, page, read)
        self.assertEqual([(a[0], b[0]) for a, b in pairs], [(".", "("), ("q", "q"), (";", ","), ("2", "2"), ("/", ")")])
        self.assertEqual((ua, [c[0] for c in ub]), ([], ["+"]))
        # the same codes in a face that is not MathTime: difflib's pairing, which needs equal characters to anchor
        times = [self.g(c[0], c[1], "NimbusRomNo9L-Regu") for c in page]
        pairs, ua, ub = judge.sequence_pairs(times, read)
        self.assertEqual([c[0] for c in ua], ["/"])
        self.assertEqual(judge.wild_align(page, read)[0], judge.sequence_pairs(page, read)[0])

    def test_a_figure_label_line_is_not_aligned_by_a_shifted_chain(self):
        # p202 L5, figure labels: the page's 3 3 F 0 2 in x order, the reading's 3 F 0 2 3. A chain of wildcard
        # pairs shifted by one (3-F, F-0, 0-2, 2-3) costs less than leaving one 3 unpaired on each side if a
        # wildcard pairs with another character too cheaply; every label then reads as another symbol
        mt = "AIFOKK+MT2MIS"
        page = [self.g(c, 10.0 + 8 * k, mt) for k, c in enumerate("33F02")]
        read = [self.g(c, 10.0 + 8 * k, "CMR10") for k, c in enumerate("3F023")]
        pairs, ua, ub = judge.sequence_pairs(page, read)
        self.assertEqual([(a[0], b[0]) for a, b in pairs], [("3", "3"), ("F", "F"), ("0", "0"), ("2", "2")])
        self.assertEqual(([c[0] for c in ua], [c[0] for c in ub]), (["3"], ["3"]))

    def test_a_stack_paired_crosswise_is_swapped(self):
        mt = "AIFOKJ+MT2MIT"
        q, two = self.g("q", 50.0, mt, y=95.0), self.g("2", 50.2, mt, y=104.0)          # q over 2, 0.2 pt apart
        rq, r2 = self.g("q", 50.1, "CMMI10", y=95.0), self.g("2", 50.0, "CMR10", y=104.0)
        anchor = (self.g("f", 30.0, "CMMI10"), self.g("f", 30.0, "CMMI10"))
        got = judge.uncrossed([anchor, (q, r2), (two, rq)], [], [])
        self.assertEqual([(a[0], b[0]) for a, b in got[1:]], [("q", "q"), ("2", "2")])
        times = (q[:7] + ("NimbusRomNo9L-Regu",) + q[8:], r2)
        self.assertEqual(judge.uncrossed([anchor, times, (two, rq)], [], [])[1:], [times, (two, rq)],
                         "only wildcard pairs: another face's characters say which is which")

    def test_another_symbol_is_the_one_a_candidate_of_another_character_fits_better(self):
        r = lambda shape: (0, 0, 0, 0, 0, shape)
        # p202's plant ( -> [: the page's ( against the reading's [ (590), Computer Modern's ( far nearer
        near = [("(", 0), ("[", 600), ("=", 913)]
        self.assertEqual(judge.wild_shape(r(590), near, "["), 590)
        self.assertGreaterEqual(judge.wild_shape(r(590), near, "["), judge.MARGIN)
        # the right reading: nothing nearer than its own character; a design difference (cmex's big ( at 194)
        self.assertEqual(judge.wild_shape(r(194), [("(", 194), ("[", 590)], "("), 0)
        # p202's worst right pairs: a script alpha nearer CM's a by 49 to 70, kept under MARGIN
        self.assertLess(judge.wild_shape(r(489), [("α", 520), ("a", 440)], "α"), judge.MARGIN)
        # case twins are one shape: a script s nearer CM's S is not another symbol
        self.assertEqual(judge.wild_shape(r(483), [("S", 376), ("s", 480), ("a", 600)], "s"), 0)
        self.assertGreater(judge.wild_shape(r(483), [("S", 376), ("a", 200)], "s"), judge.MARGIN)
        self.assertEqual(judge.wild_shape(r(-1), [], "("), 0, "nothing to compare: not flagged")
        # below MARGIN the page's text layer is the second witness (lib:2e7715ad935a p202, a planted 8 for the page's 5)
        near = [("3", 528), ("5", 405), ("6", 513), ("8", 528)]
        self.assertLess(judge.wild_shape(r(528), near, "8"), judge.MARGIN)
        self.assertEqual(judge.wild_word(r(528), near, "5", "8"), "glyph", "layer and shape both say 5")
        self.assertEqual(judge.wild_word(r(528), near, "D", "8"), "undecided", "a third character is nearest")
        self.assertEqual(judge.wild_word(r(405), near, "D", "5"), "", "the partner is nearest: the layer errs")
        self.assertEqual(judge.wild_word(r(300), [("g", 360), ("q", 300)], "g", "q"), "undecided", "nearest by a hair")
        self.assertEqual(judge.wild_word(r(289), [("(", 289), (".", 850)], ".", "("), "", "nearest by far")
        self.assertEqual(judge.wild_word(r(-1), [], "5", "8"), "", "no candidates")
        self.assertEqual(judge.wild_word(r(-1), [("5", 405)], "5", "8"), "undecided", "no shape, no character: no witness")
        self.assertEqual(judge.wild_word(r(528), near, "8", "8"), "", "one character")
        self.assertEqual(judge.wild_word(r(440), [("\u03b1", 520), ("a", 400)], "&#x3bc;", "&#xb5;"), "", "two spellings")
        res = collections.Counter()
        args = ("5", "8", "xi", "-", "MT2MIT", False, 0.0)
        self.assertEqual([judge.count(res, *args, shape=123, word=w) for w in ("glyph", "undecided", "")], ["g", "u", "-"])
        self.assertEqual((res["glyph"], res["undecided"], res["wildcard_flagged"], res["flagged"]), (1, 1, 1, 2))

    def test_a_known_code_is_compared_as_its_symbol(self):
        """the loop's rule for a known code: the symbol is trusted, its shape no longer asked, and a sign has no slant"""
        mt = "AIFOKJ+MT2MIT"
        self.assertEqual(judge.known_code("period", mt, "xi", "-"), ("(", "x", "-"), "( is upright in both")
        self.assertEqual(judge.known_code("ogonek", mt, "xi", "xi"), ("&#x3b1;", "xi", "xi"), "a letter keeps its slant")
        self.assertEqual(judge.known_code("Scaron", "MT2SYT", "x", "-"), ("", "x", "-"))
        res = collections.Counter()
        t, sa, sb = judge.known_code("period", mt, "xi", "-")
        self.assertEqual([judge.count(res, t, tb, sa, sb, mt, True, 0.0, trusted=t != tb) for tb in "([,"], ["-", "g", "g"])
        self.assertEqual((res["glyph"], res["style"], res["undecided"], res["wildcard"]), (2, 0, 0, 0))

    #: every code the judge may trust, by hand: the font, the glyph's name, the symbol, and what TeX's own font of that
    #: kind has at the code (None: MathTime's own place). An entry added to the table without a line here fails
    CODES = [("MT2SYT", "NUL", "\u2212", ("cmsy10", 0, "minus")), ("MT2SYT", "SOH", "\u22c5", ("cmsy10", 1, "periodcentered")),
             ("MT2SYS", "ETX", "\u2217", ("cmsy10", 3, "asteriskmath")), ("MT2SYT", "SI", "\u2022", ("cmsy10", 15, "bullet")),
             ("MT2SYT", "exclam", "\u2192", ("cmsy10", 33, "arrowright")), ("MT2SYT", "C", "+", None),
             ("MT2SYT", "D", "=", None), ("MT2MIT", "ogonek", "\u03b1", None), ("MT2MIT", "period", "(", None),
             ("MT2MIT", "slash", ")", None), ("MT2MIT", "colon", ".", ("cmmi10", 58, "period")),
             ("MT2MIT", "semicolon", ",", ("cmmi10", 59, "comma")), ("MT2MIT", "equal", "/", ("cmmi10", 61, "slash")),
             ("MT2EXA", "NUL", "(", ("cmex10", 0, "parenleftbig")), ("MT2EXA", "SOH", ")", ("cmex10", 1, "parenrightbig")),
             ("MT2EXA", "e", "\u02dc", ("cmex10", 101, "tildewide"))]

    def test_the_codes_of_mathtime_pro_2_one_by_one(self):
        for font, name, symbol, tex in self.CODES:
            with self.subTest(font=font, name=name):
                self.assertEqual(judge.html.unescape(judge.mt2_symbol("ABCDEF+" + font, name)), symbol)
                if tex:
                    pfb = subprocess.run(["kpsewhich", tex[0] + ".pfb"], capture_output=True, text=True).stdout.strip()
                    with open(pfb, "rb") as f:
                        self.assertTrue(re.search(b"dup %d */%s put" % (tex[1], tex[2].encode()), f.read(9000)), tex)
        self.assertEqual({(re.match("MT2(..)", f)[1], n): s for f, n, s, _ in self.CODES}, judge.MT2_CODES)
        for font, name in (("MT2SYT", "Scaron"), ("MT2SYT", "seven"), ("MT2MIT", "C"), ("MT2MIT", "q"), ("MT2HRBT", "E"),
                           ("MT2SYAT", "C"), ("MT2EXE", "NUL"), ("MT2BSYT", "C"), ("MT2BMIT", "period"), ("MTSYN", "C"), ("CMSY10", "C"), ("MT2SYT", "")):
            self.assertEqual(judge.mt2_symbol(font, name), "", (font, name))

    def test_a_wildcard_pair_is_measured_by_its_shape(self):
        mt = "AIFOKJ+MT2SYT"
        res = collections.Counter()
        self.assertEqual(judge.count(res, "D", "+", "x", "-", mt, True, 0.0, shape=600), "g")
        self.assertEqual(judge.count(res, "D", "=", "x", "-", mt, False, 0.0, shape=0), "-")
        self.assertEqual(judge.count(res, "D", "=", "x", "-", mt, False, 0.9, shape=0), "g", "its place still counts")
        self.assertEqual((res["wildcard"], res["wildcard_flagged"], res["glyph"], res["misplaced"], res["unmeasurable"]),
                         (3, 1, 2, 1, 0))
        res = collections.Counter()                     # without a shape: a face TeX cannot set, as before
        self.assertEqual(judge.count(res, "D", "+", "x", "-", mt, True, 0.0), "u", "without a shape: undecided")
        self.assertEqual(res["unmeasurable"], 1)
        self.assertTrue(judge.wild("AIFOKJ+MT2MIT") and judge.wild("MT2EXA") and not judge.wild("MTMI"))

    @unittest.skipUnless(shutil.which("kpsewhich") and os.path.exists(judge.INKCMP), "needs kpsewhich and build/inkcmp")
    def test_the_shape_is_each_glyph_in_its_own_box(self):
        F = judge.CandidateFonts(0)
        self.assertEqual(sorted(F.by), ["cmex10", "cmmi10", "cmr10", "cmsy10"])
        self.assertFalse([c for c in judge.CANDIDATES if c[0] not in F.by])
        e = 4000 / 72.0
        side = lambda f, n, X=100.0: ([F.by[f]], n, (e, 0.0, 0.0, -e), X, 150.0)
        W = (80, 60, 220, 330)
        r, _ = judge.glyph_job([F], [(side("cmr10", "parenleft"), side("cmr10", "parenleft", 120.0), W),
                                     (side("cmr10", "parenleft"), side("cmr10", "bracketleft"), W),
                                     (side("cmr10", "parenleft"), side("cmex10", "parenleftbig"), W),
                                     (side("cmr10", "parenleft"), side("cmr10", "equal"), W)], None)
        shapes = [v[5] for v in r]
        self.assertEqual(shapes[0], 0, "place drops out")
        self.assertGreater(shapes[1] - shapes[2], judge.MARGIN, "a bracket is farther than a bigger parenthesis")
        self.assertGreater(shapes[3], 900)


class JudgeComposedAccents(unittest.TestCase):
    """TeX's \\"u draws u and a dieresis, two glyphs; the reading's u-dieresis is one (T1). The page's accent folds into
    its base where the reading's line holds the composed character (lib:99ced4f13e9a p5: 25 dieresis and their bases
    unpaired, and the reading's 25 u/a/o-dieresis). Sizes: 10 pt, CMR10's u (quad 5.6 pt wide) and dieresis."""

    @staticmethod
    def g(t, x0, x1, y=100.0, font="CMR10"):
        return (t, x0, y, x0, y - 7.5, x1, y + 2.5, font, 10.0)

    def test_the_accent_folds_into_the_base_the_reading_composes(self):
        u, die, n = self.g("u", 10.0, 15.6), self.g("&#xa8;", 10.6, 15.6), self.g("n", 15.6, 21.2)
        read = [self.g("&#xfc;", 10.0, 15.6), self.g("n", 15.6, 21.2)]
        got = judge.composed([u, die, n], read)
        self.assertEqual([c[0] for c in got], ["&#xfc;", "n"])
        self.assertEqual(got[0][1:3], u[1:3], "the base's origin")
        self.assertEqual(got[0][3:7], (10.0, 92.5, 15.6, 102.5))
        self.assertIsNot(got[0], u, "a new glyph: judged on the page's ink")

    def test_the_accent_stays_where_the_reading_sets_it_apart(self):
        a, die = self.g("a", 10.0, 15.0, font="CMMI10"), self.g("&#xa8;", 10.4, 15.0)
        apart = [self.g("a", 10.0, 15.0, font="CMMI10"), self.g("&#xa8;", 10.4, 15.0)]   # \\ddot{a} in maths
        self.assertEqual(judge.composed([a, die], apart), [a, die])
        other = [self.g("&#xe4;", 30.0, 35.0)]                                  # composed, but not a + dieresis here
        u, udie = self.g("u", 10.0, 15.6), self.g("&#xa8;", 10.6, 15.6)
        self.assertEqual(judge.composed([u, udie], other), [u, udie], "u + dieresis is not a-dieresis")
        far = self.g("&#xa8;", 30.0, 35.0)                                      # over no letter
        self.assertEqual(judge.composed([u, far], [self.g("&#xfc;", 10.0, 15.6)]), [u, far])
        low = self.g("&#xa8;", 10.6, 15.6, y=130.0)                             # another baseline
        self.assertEqual(judge.composed([u, low], [self.g("&#xfc;", 10.0, 15.6)]), [u, low])


class JudgeGroupInStep(unittest.TestCase):
    """A batch group's PDF passes its page count; a job's lines must also sit on their own pages (`in_step`): a line
    set on no page and another on two leave the count right and the jobs between on other jobs' pages
    (board-hybrid lib:1b0220837bfd p310 at b866b9a: residual 1.73 against .0424 alone)."""

    LINES = ["We can see that there are also singlets in the decomposition of the",
             "three-forms. This means that there is also a non-vanishing",
             "defined real \\(2\\)-form \\(J\\) and complex \\(3\\)-form \\(\\Omega\\). These are called",
             "and \\(\\Omega\\). We can also define the five-forms, which are",
             "One can actually show that the forms \\((J, \\Omega)\\) where"]

    def pages(self, lines):
        return [re.sub(r"\\[()]|\\[A-Za-z]+|[{}]", "", t) for t in lines]

    def test_a_job_on_its_own_pages_is_in_step(self):
        other = ["(144.13)", "electromagnetic potential A"]
        self.assertTrue(judge.in_step(self.LINES, other + self.pages(self.LINES) + other, 2))

    def test_a_job_shifted_by_a_page_is_not(self):
        pages = ["(144.13)", "(144.13)"] + self.pages(self.LINES) + ["electromagnetic potential A"]
        self.assertFalse(judge.in_step(self.LINES, pages, 1), "one page early")
        self.assertFalse(judge.in_step(self.LINES, pages, 3), "one page late")
        self.assertTrue(judge.in_step(self.LINES, pages, 2))

    def test_a_line_that_did_not_compile_is_not_counted(self):
        # one-line jobs of near-alike text (JudgeBatch): the failed line's page is an empty box, which any
        # neighbour's page would beat
        lines = ["A line \\textbf{bold} with \\nosuchmacro and a sign here."]
        pages = ["The mean value of the sample, and 70% of it.", "",
                 "The mean value M of the sample in question."]
        self.assertFalse(judge.in_step(lines, pages, 1))
        self.assertTrue(judge.in_step(lines, pages, 1, {0}))

    def test_a_job_with_too_few_letters_is_not_judged(self):
        self.assertTrue(judge.in_step(["\\( 2 \\)", "\\( 0 \\)", "\\( F_{1} \\)"], ["1", "2", "0", "F"], 0))


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class JudgeOT1Accents(unittest.TestCase):
    """A page whose text is OT1 Computer Modern built its accented letters from the letter and cm's own accent (\\"u:
    u and a dieresis); the judge's T1 would set cm-super's precomposed glyph, whose dieresis sits elsewhere
    (lib:df2a41d5c1f2 p1, lib:99ced4f13e9a p5: right umlauts flagged at solid 8 to 17). In any CM face: p5 prints only
    CMTI, its quotes too."""

    def page(self, d, body, pre=""):
        with open(os.path.join(d, "p.tex"), "w") as fh:
            fh.write("\\documentclass{article}" + pre + "\\pagestyle{empty}\\begin{document}" + body + "\\end{document}\n")
        subprocess.run(["pdflatex", "-interaction=nonstopmode", "p.tex"], cwd=d, capture_output=True, check=True)
        return os.path.join(d, "p.pdf")

    def test_an_ot1_page_in_italic_only_gets_cm_accents_and_quotes(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-ot1-") as d:
            pdf = self.page(d, "\\itshape \\\"Ubung ``f\\\"ur'' die Pr\\\"ufung")
            fam, pre = judge.font_preamble(pdf, 1)
            self.assertEqual(fam, "cm")
            self.assertIn(judge.OT1_ACCENTS, pre)
            self.assertIn(judge.OT1_QUOTES, pre)

    def test_a_t1_page_keeps_cm_super(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-t1-") as d:
            pdf = self.page(d, "\\\"Ubung ``f\\\"ur'' die Pr\\\"ufung", "\\usepackage[T1]{fontenc}")
            fam, pre = judge.font_preamble(pdf, 1)
            self.assertNotIn(judge.OT1_ACCENTS, pre)
            self.assertNotIn(judge.OT1_QUOTES, pre)

    def test_an_lm_page_with_a_little_cmr_keeps_its_composed_letters(self):
        # heldout lib Uebung12 p2: text in LM Roman (T1, one glyph for o-dieresis), CMR10 only in the maths; the
        # page's umlauts were set as letter and accent and 17 more glyphs went unpaired (0.0294 -> 0.0548)
        with tempfile.TemporaryDirectory(prefix="test-judge-lm-") as d:
            body = ("\\\"Ubung f\\\"ur die Pr\\\"ufung, und die L\\\"osung der \\\"Ubungsaufgabe. " * 3
                    + "{\\fontencoding{OT1}\\fontfamily{cmr}\\selectfont 12}")
            pdf = self.page(d, body, "\\usepackage{lmodern}\\usepackage[T1]{fontenc}")
            fonts = subprocess.run(["pdffonts", pdf], capture_output=True, text=True).stdout
            self.assertIn("CMR10", fonts, "the fixture holds both faces")
            self.assertIn("LMRoman10", fonts)
            fam, pre = judge.font_preamble(pdf, 1)
            self.assertNotIn(judge.OT1_ACCENTS, pre)

    def test_the_reading_sets_the_letter_and_the_accent(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-ot1-set-") as d:
            pdf = self.page(d, "Pr\u00fcfung", "\\usepackage[utf8]{inputenc}\\usepackage[T1]{fontenc}" + judge.OT1_ACCENTS)
            got = [judge.html.unescape(c[0]) for c in judge.chars(pdf, 1, 1)[0]]
            self.assertNotIn("\u00fc", got)
            self.assertEqual(got[:4], ["P", "r", "u", "\u00a8"] if got.index("u") < got.index("\u00a8")
                             else ["P", "r", "\u00a8", "u"])


LINE_BOX = re.compile(r'<line xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">')


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS + ("fontforge", "afm2tfm", "kpsewhich")),
                     "needs " + ", ".join(TOOLS + ("fontforge", "afm2tfm", "kpsewhich")))
class ScriptLettersInThePagesOwnFace(unittest.TestCase):
    """\\mathscr in a script face TeX has no copy of is set from the page's own program, at the page's scale (held-out
    lib:45f88c7592a6 p159: Harman-Script at 0.8, 7.97 pt in 9.96 pt text, a simple Type 1C font; every \\mathscr{D}
    a glyph finding against RSFS, right or wrong). The fixture: TeX Live's QTMerryScript renamed and converted to
    Type 1, so that no TeX font has its name, loaded at 0.8 as the page loads Harman-Script"""
    RIGHT = ["Just as there is a natural bijection $\\mathscr{D}\\colon A \\to B$ here,",
             "there is a unique isomorphism $\\mathscr{O}_{x} \\cong \\mathscr{D}^{2}$ of rings."]

    @classmethod
    def setUpClass(cls):
        src = subprocess.run(["kpsewhich", "QTMerryScript.otf"], capture_output=True, text=True).stdout.strip()
        if not src:
            raise unittest.SkipTest("needs QTMerryScript.otf")
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-script-")
        d = cls.tmp.name
        subprocess.run(["fontforge", "-lang=ff", "-c", 'Open($1); SetFontNames("FixtureScript", "FixtureScript", '
                        '"FixtureScript"); Generate("fixscr.pfb")', src], cwd=d, capture_output=True, check=True)
        subprocess.run(["afm2tfm", "fixscr.afm", "fixscr.tfm"], cwd=d, capture_output=True, check=True)
        with open(os.path.join(d, "page.tex"), "w") as fh:
            fh.write("\\documentclass[10pt]{article}\\usepackage[margin=2.5cm]{geometry}"
                     "\\pdfmapline{+fixscr FixtureScript <fixscr.pfb}\\DeclareFontFamily{U}{fixscr}{}"
                     "\\DeclareFontShape{U}{fixscr}{m}{n}{<-> s*[0.8] fixscr}{}\\DeclareMathAlphabet{\\mathscr}{U}{fixscr}{m}{n}"
                     "\\pagestyle{empty}\\begin{document}\\noindent " + "\\par\\noindent ".join(cls.RIGHT)
                     + "\\end{document}\n")
        subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                       capture_output=True, check=True)
        cls.pdf = os.path.join(d, "page.pdf")
        x = subprocess.run(["pdftotext", "-bbox-layout", cls.pdf, "-"], capture_output=True, text=True, check=True).stdout
        boxes = []                                   # a superscript's box joins its line's
        for b in sorted((tuple(float(v) for v in m) for m in LINE_BOX.findall(x)), key=lambda b: b[1]):
            if boxes and b[1] < boxes[-1][3] - 3:
                boxes[-1] = (min(boxes[-1][0], b[0]), min(boxes[-1][1], b[1]), max(boxes[-1][2], b[2]),
                             max(boxes[-1][3], b[3]))
            else:
                boxes.append(b)
        cls.boxes = boxes

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    run_judge = lambda self, name, texts: JudgeSetterTrueType.run_judge(self, name, texts)

    def findings(self, out):
        return [ln.split()[2:4] for ln in out.splitlines() if ln.startswith("G ") and ln.split()[-1] != "-"]

    def test_the_fixture_is_the_pages_kind(self):
        self.assertEqual(len(self.boxes), 2)
        fonts = subprocess.run(["pdffonts", self.pdf], capture_output=True, text=True).stdout
        self.assertRegex(fonts, r"FixtureScript +Type 1 ")
        self.assertEqual(judge.font_preamble(self.pdf, 1)[0], "cm")

    def test_a_right_reading_has_no_finding(self):
        res, out = self.run_judge("right", self.RIGHT)
        self.assertEqual(res["glyph"], 0, self.findings(out))

    def test_a_plain_letter_and_another_script_letter_stay_findings(self):
        res, out = self.run_judge("wrong", [self.RIGHT[0].replace("\\mathscr{D}", "D"),
                                            self.RIGHT[1].replace("\\mathscr{D}", "\\mathscr{O}")])
        got = self.findings(out)
        self.assertIn(["D", "D"], got, "a plain D for the script D")
        self.assertIn(["D", "O"], got, "a script O for the script D")

    def test_a_mathcal_reading_is_set_in_the_pages_one_script_face(self):
        """the page draws no capital in CMSY: \\mathcal is its one script alphabet too (`script_preamble`)"""
        res, out = self.run_judge("cal", [t.replace("\\mathscr", "\\mathcal") for t in self.RIGHT])
        self.assertEqual(res["glyph"], 0, self.findings(out))


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class UprightSymbolGreek(unittest.TestCase):
    """a page that prints its lowercase Greek in upright Symbol has its \\alpha set there, not in CMMI's italic (held-out
    lib:382635c9325b p3: α, δ, θ in StandardSymL, every one a glyph finding in every column); a page that slants
    Symbol by a matrix keeps CMMI's (lib:2ffb2566c9f4 p78: a shear of 0.22). upgreek's Symbol option, as an author
    sets it; the slanted page shears the same glyphs by the page matrix"""
    RIGHT = ["The angle $\\alpha + x$ grows with the time here,", "and the phase $\\theta = 2y$ is constant for all rings."]
    SLANT = "\\pdfsave\\pdfsetmatrix{1 0 0.22 1}\\hbox{$%s$}\\pdfrestore"

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-symgreek-")
        cls.pdf, cls.boxes = {}, {}
        for v in ("up", "slant"):
            a, t = ("\\upalpha", "\\uptheta") if v == "up" else (cls.SLANT % "\\upalpha", cls.SLANT % "\\uptheta")
            d = os.path.join(cls.tmp.name, v)
            os.makedirs(d)
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[10pt]{article}\\usepackage[margin=2.5cm]{geometry}\\usepackage{times}"
                         "\\usepackage[Symbol]{upgreek}\\pagestyle{empty}\\begin{document}\\noindent The angle $%s + x$ "
                         "grows with the time here,\\par\\noindent and the phase $%s = 2y$ is constant for all rings."
                         "\\end{document}\n" % (a, t))
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            cls.pdf[v] = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", cls.pdf[v], "-"], capture_output=True, text=True,
                               check=True).stdout
            cls.boxes[v] = [tuple(float(z) for z in m) for m in LINE_BOX.findall(x)]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_judge(self, name, texts):
        self.pdf, self.boxes = UprightSymbolGreek.pdf["up"], UprightSymbolGreek.boxes["up"]
        return JudgeSetterTrueType.run_judge(self, name, texts)

    def findings(self, out):
        return [ln.split()[2:4] for ln in out.splitlines() if ln.startswith("G ") and ln.split()[-1] != "-"]

    def test_the_fixtures(self):
        self.assertEqual([len(self.boxes[v]) for v in ("up", "slant")], [2, 2])
        self.assertTrue(judge.symbol_unslanted(self.pdf["up"], 1))
        self.assertFalse(judge.symbol_unslanted(self.pdf["slant"], 1), "slanted by the page matrix")

    def test_upright_symbol_sets_the_greek_and_slanted_does_not(self):
        self.assertIn("inkgreekup", judge.font_preamble(self.pdf["up"], 1)[1])
        self.assertNotIn("inkgreekup", judge.font_preamble(self.pdf["slant"], 1)[1])

    def test_a_right_reading_has_no_finding(self):
        res, out = self.run_judge("right", self.RIGHT)
        self.assertEqual(res["glyph"], 0, self.findings(out))

    def test_the_slanted_page_at_its_own_shear(self):
        # `symbol_shear`, `slanted_symbol_greek`: psyro slants by .167, this page (as Word's lib:2ffb2566c9f4) by .22
        self.assertAlmostEqual(judge.symbol_shear(self.pdf["slant"], 1), 0.22, places=2)
        self.assertIsNone(judge.symbol_shear(self.pdf["up"], 1))
        self.assertIn('" 0.220 SlantFont "', judge.font_preamble(self.pdf["slant"], 1)[1])
        self.assertNotIn("SlantFont", judge.font_preamble(self.pdf["up"], 1)[1])
        kinds = {("Symbol", "G"): 12}
        self.assertEqual(judge.greek_preamble(kinds, [judge.MATHPTMX], lambda: False, lambda: 0.18), [],
                         "within SYMBOL_SHEAR_STEP of psyro's .167: psyro")
        self.assertEqual(judge.greek_preamble(kinds, [judge.MATHPTMX], lambda: False, lambda: 0.22),
                         [judge.slanted_symbol_greek(0.22)])
        self.assertIn("{\\phi}{\\mathord}{inkgreeksl}{`f}", judge.slanted_symbol_greek(0.22), "psyro's \\phi")

    def test_a_right_reading_of_the_slanted_page_has_no_finding(self):
        self.pdf, self.boxes = UprightSymbolGreek.pdf["slant"], UprightSymbolGreek.boxes["slant"]
        res, out = JudgeSetterTrueType.run_judge(self, "right-slant", self.RIGHT)
        self.assertEqual(res["glyph"], 0, self.findings(out))
        self.assertEqual((res["a_unpaired"], res["b_unpaired"]), (0, 0))

    def test_a_latin_letter_and_another_greek_letter_stay_findings(self):
        res, out = self.run_judge("wrong", [self.RIGHT[0].replace("\\alpha", "a"),
                                            self.RIGHT[1].replace("\\theta", "\\vartheta")])
        got = self.findings(out)
        self.assertIn(["&#x3b1;", "a"], got)
        self.assertIn(["&#x3b8;", "&#x3d1;"], got)


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS + ("fontforge", "afm2tfm", "kpsewhich")),
                     "needs " + ", ".join(TOOLS + ("fontforge", "afm2tfm", "kpsewhich")))
class ScaledComputerModern(unittest.TestCase):
    """a figure set in Computer Modern and scaled: CMR12 at 7.06 pt, CMSS17 at 8.39 (held-out lib:5eaca668d00e p12,
    a Times page). LaTeX takes the 7 and 8 pt designs at those sizes, another shape for every glyph: each line is set
    in the page's design, scaled (`cm_scaled`), its \\textsf too"""
    RIGHT = ["The labels below are set in a figure $x^{2}$ here, and the body of the page is in Times Roman,",
             "as in the paper whose figure was scaled down and placed between two paragraphs of its text.",
             "{\\font\\x=cmr12 at 7.06pt \\x 25 50 75 100 125 150}",
             "{\\font\\x=cmss17 at 8.39pt \\x Number of nodes and edges}"]
    READ = ["The labels below are set in a figure $x^{2}$ here, and the body of the page is in Times Roman,",
            "as in the paper whose figure was scaled down and placed between two paragraphs of its text.",
            "25 50 75 100 125 150",
            "\\textsf{Number of nodes and edges}"]

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-cmscaled-")
        d = cls.tmp.name
        with open(os.path.join(d, "page.tex"), "w") as fh:
            fh.write("\\documentclass[10pt]{article}\\usepackage[margin=2.5cm]{geometry}\\usepackage{times}\\pagestyle{empty}"
                     "\\begin{document}\\noindent " + "\\par\\noindent ".join(cls.RIGHT) + "\\end{document}\n")
        subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                       capture_output=True, check=True)
        cls.pdf = os.path.join(d, "page.pdf")
        x = subprocess.run(["pdftotext", "-bbox-layout", cls.pdf, "-"], capture_output=True, text=True, check=True).stdout
        cls.boxes = [tuple(float(v) for v in m) for m in LINE_BOX.findall(x)]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    run_judge = lambda self, name, texts: JudgeSetterTrueType.run_judge(self, name, texts)

    def findings(self, out):
        return [ln.split()[2:4] + ln.split()[11:12] for ln in out.splitlines() if ln.startswith("G ") and ln.split()[-1] != "-"]

    def test_the_fixture_is_the_pages_kind(self):
        self.assertEqual(len(self.boxes), 4)
        self.assertEqual(judge.font_preamble(self.pdf, 1)[0], "times")

    def test_a_right_reading_has_no_finding(self):
        res, out = self.run_judge("right", self.READ)
        self.assertEqual(res["glyph"] + res["style"] + res["a_unpaired"] + res["b_unpaired"], 0, self.findings(out))
        self.assertGreaterEqual(sum(1 for ln in out.splitlines() if ln.startswith("G ") and " CMSS17 " in ln), 20)

    def test_a_wrong_character_stays_a_finding(self):
        res, out = self.run_judge("wrong", self.READ[:2] + [self.READ[2].replace("75", "76"), self.READ[3]])
        self.assertGreaterEqual(res["glyph"], 1, "76 for 75")

    def test_the_fd_choice_stands_at_a_designs_own_size(self):
        g = lambda f: ("a", 0, 0, 0, 0, 0, 0, f, 7)
        self.assertEqual(judge.cm_scaled([g("ABCDEF+CMR12")] * 3, 7.0), "cmr12")
        self.assertEqual(judge.cm_scaled([g("CMSS17")], 8.42), "cmss17")
        self.assertIsNone(judge.cm_scaled([g("CMR12")], 12.0))
        self.assertIsNone(judge.cm_scaled([g("CMR12")], 13.0), "the fd's own 12 pt design")
        self.assertIsNone(judge.cm_scaled([g("CMR17")], 20.0))
        self.assertIsNone(judge.cm_scaled([g("CMR10")], 10.0))
        self.assertIsNone(judge.cm_scaled([g("NimbusRomNo9L-Regu")], 7.0))


class RowsMatchedAsRows(unittest.TestCase):
    """a display of several rows whose reading set a block on another row, x unchanged, is a finding (`row_placed`).
    The shape of 10 of 110 wrong readings of exact aligned displays (eqlists' judged records) that read exact on
    31c709b: an align*'s first left side set on its second row"""
    ROWS = ["uvwxyz &= a+b+c+d", "&= e+f+g+h"]
    BODY = "Two rows of an alignment, between two lines of text."

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-rows-")
        d = cls.tmp.name
        with open(os.path.join(d, "page.tex"), "w") as fh:
            fh.write("\\documentclass[10pt]{article}\\usepackage{amsmath}\\pagestyle{empty}\\begin{document}\\noindent "
                     + cls.BODY + "\\begin{align*}" + "\\\\".join(cls.ROWS) + "\\end{align*}\\noindent " + cls.BODY
                     + "\\end{document}\n")
        subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                       capture_output=True, check=True)
        cls.pdf = os.path.join(d, "page.pdf")
        x = subprocess.run(["pdftotext", "-bbox-layout", cls.pdf, "-"], capture_output=True, text=True, check=True).stdout
        cls.boxes = [tuple(float(v) for v in m) for m in LINE_BOX.findall(x)]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_judge(self, name, rows):
        d = os.path.join(self.tmp.name, name)
        os.makedirs(d)
        wpt, hpt = judge.page_size(self.pdf, 1)
        k = 200 / 72
        b = [x for x in self.boxes if x[3] - x[1] < 20]
        disp = (min(x[0] for x in b[1:-1]), min(x[1] for x in b[1:-1]), max(x[2] for x in b[1:-1]), max(x[3] for x in b[1:-1]))
        lines = [{"type": "text", "text": self.BODY, "region": self.region(b[0], k)},
                 {"type": "math", "text": "\\[\\begin{aligned}" + "\\\\".join(rows) + "\\end{aligned}\\]", "region": self.region(disp, k)},
                 {"type": "text", "text": self.BODY, "region": self.region(b[-1], k)}]
        lj = os.path.join(d, "r.lines.json")
        with open(lj, "w") as fh:
            json.dump({"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k),
                                  "lines": lines}]}, fh)
        out = io.StringIO()
        res = judge.judge(self.pdf, 1, lj, os.path.join(d, "w"), out=out, route="glyph")
        return res, out.getvalue()

    @staticmethod
    def region(b, k):
        return {"top_left_x": int(b[0] * k) - 2, "top_left_y": int(b[1] * k) - 2,
                "width": int((b[2] - b[0]) * k) + 4, "height": int((b[3] - b[1]) * k) + 4}

    def findings(self, out):
        return [ln.split()[2:4] + ln.split()[16:] for ln in out.splitlines() if ln.startswith("G ") and ln.split()[-1] != "-"]

    def test_the_fixture_has_two_rows(self):
        self.assertEqual(len(self.boxes), 4, self.boxes)

    def test_the_right_reading_has_no_finding(self):
        res, out = self.run_judge("right", self.ROWS)
        self.assertEqual(res["glyph"] + res["a_unpaired"] + res["b_unpaired"], 0, self.findings(out))
        self.assertGreaterEqual(res["glyphs"], 2 * len(self.BODY.replace(" ", "")) + 20)

    def test_a_left_side_on_the_next_row_is_misplaced(self):
        res, out = self.run_judge("moved", ["&= a+b+c+d", "uvwxyz &= e+f+g+h"])
        self.assertEqual((res["a_unpaired"], res["b_unpaired"]), (0, 0), "every glyph pairs: only its place tells")
        self.assertGreaterEqual(res["misplaced"], 6, self.findings(out))

    def test_two_rows_swapped_are_misplaced(self):
        res, out = self.run_judge("swapped", ["&= e+f+g+h", "uvwxyz &= a+b+c+d"])
        self.assertGreaterEqual(res["glyph"], 6, self.findings(out))


class ProseRowsKeepTheirPlace(unittest.TestCase):
    """a prose line that covers a justified paragraph's two printed rows, read row by row: `row_placed` is for formula
    lines only, and a right reading here has no finding (the page stretches its first row, the reading does not).
    With the rows swapped it stays a finding"""
    ROWS = ["A paragraph of the page set justified in the default face,", "two lines long, so the first is stretched."]

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-prose-rows-")
        d = cls.tmp.name
        with open(os.path.join(d, "page.tex"), "w") as fh:
            fh.write("\\documentclass[10pt]{article}\\usepackage[textwidth=9cm]{geometry}\\pagestyle{empty}"
                     "\\begin{document}\\noindent " + " ".join(cls.ROWS) + "\\par\\vspace{2em}\\noindent Another line."
                     "\\end{document}\n")
        subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                       capture_output=True, check=True)
        cls.pdf = os.path.join(d, "page.pdf")
        x = subprocess.run(["pdftotext", "-bbox-layout", cls.pdf, "-"], capture_output=True, text=True, check=True).stdout
        cls.boxes = [tuple(float(v) for v in m) for m in LINE_BOX.findall(x)]
        cls.words = [" ".join(re.findall(r"<word[^>]*>([^<]*)</word>", ln)) for ln in re.findall(r"<line.*?</line>", x, re.S)]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_judge(self, name, text):
        d = os.path.join(self.tmp.name, name)
        os.makedirs(d)
        wpt, hpt = judge.page_size(self.pdf, 1)
        k = 200 / 72
        b = self.boxes
        par = (min(b[0][0], b[1][0]), b[0][1], max(b[0][2], b[1][2]), b[1][3])
        lines = [{"type": "text", "text": text, "region": RowsMatchedAsRows.region(par, k)},
                 {"type": "text", "text": "Another line.", "region": RowsMatchedAsRows.region(b[2], k)}]
        lj = os.path.join(d, "r.lines.json")
        with open(lj, "w") as fh:
            json.dump({"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k),
                                  "lines": lines}]}, fh)
        return judge.judge(self.pdf, 1, lj, os.path.join(d, "w"), out=io.StringIO(), route="glyph")

    def test_the_fixture_is_two_justified_rows(self):
        self.assertEqual(self.words[:2], self.ROWS)
        self.assertGreater(self.boxes[0][2] - self.boxes[0][0], 1.4 * (self.boxes[1][2] - self.boxes[1][0]))

    def test_a_right_reading_row_by_row_has_no_finding(self):
        res = self.run_judge("right", "\\\\ ".join(self.ROWS))
        self.assertEqual(res["lines_by_row"], 1)
        self.assertEqual((res["glyph"], res["misplaced"], res["a_unpaired"], res["b_unpaired"]), (0, 0, 0, 0))

    def test_the_rows_swapped_stay_a_finding(self):
        res = self.run_judge("swapped", "\\\\ ".join(self.ROWS[::-1]))
        self.assertGreaterEqual(res["misplaced"], 6)


class UndeclaredPageScripts(unittest.TestCase):
    """a page whose maths sizes nothing declares (no CM maths letters vote, as on a Word or Times page) has its scripts
    set at the size it prints them, measured from them (`line_math_sizes`, 1b; heldout lib:2ffb2566c9f4 p78: MathType's
    0.58 set at mathptmx's 0.74). The fixture: mathptmx with MathType's script size, 5.8 of 10"""
    TEXT = "A line of text above the display."
    DISP = "x_{i}+y_{j}+z_{k}+a_{n}+b_{m}+c_{p}=d_{q}"

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-undeclared-scripts-")
        d = cls.tmp.name
        with open(os.path.join(d, "page.tex"), "w") as fh:
            fh.write("\\documentclass{article}\\usepackage{mathptmx}\\DeclareMathSizes{10}{10}{5.8}{4.2}"
                     "\\pagestyle{empty}\\begin{document}\\noindent " + cls.TEXT + "\\[" + cls.DISP + "\\]\\noindent "
                     + cls.TEXT + "\\end{document}\n")
        subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                       capture_output=True, check=True)
        cls.pdf = os.path.join(d, "page.pdf")
        x = subprocess.run(["pdftotext", "-bbox-layout", cls.pdf, "-"], capture_output=True, text=True, check=True).stdout
        cls.boxes = [tuple(float(v) for v in m) for m in LINE_BOX.findall(x)]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_judge(self, name, disp):
        d = os.path.join(self.tmp.name, name)
        os.makedirs(d)
        wpt, hpt = judge.page_size(self.pdf, 1)
        k = 200 / 72
        b, region = self.boxes, RowsMatchedAsRows.region
        lines = [{"type": "text", "text": self.TEXT, "region": region(b[0], k)},
                 {"type": "math", "text": "\\[" + disp + "\\]", "region": region(b[1], k)},
                 {"type": "text", "text": self.TEXT, "region": region(b[2], k)}]
        lj = os.path.join(d, "r.lines.json")
        with open(lj, "w") as fh:
            json.dump({"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k),
                                  "lines": lines}]}, fh)
        out = io.StringIO()
        res = judge.judge(self.pdf, 1, lj, os.path.join(d, "w"), out=out, route="glyph")
        return res, out.getvalue()

    def findings(self, out):
        return [ln.split()[2:4] + ln.split()[11:12] for ln in out.splitlines() if ln.startswith("G ") and ln.split()[-1] != "-"]

    def test_the_page_declares_nothing(self):
        self.assertEqual(len(self.boxes), 3, self.boxes)
        ac = judge.chars(self.pdf, 1, 1)[0]
        self.assertEqual(judge.math_sizes(ac), "")
        self.assertIn(5.78, {round(c[8], 2) for c in ac})

    def test_its_scripts_read_right_have_no_finding(self):
        res, out = self.run_judge("right", self.DISP)
        self.assertEqual(res["glyph"] + res["a_unpaired"] + res["b_unpaired"], 0, self.findings(out))

    def test_a_wrong_subscript_stays_a_finding(self):
        res, out = self.run_judge("wrong", self.DISP.replace("b_{m}", "b_{w}"))
        self.assertIn(["m", "w"], [f[:2] for f in self.findings(out)])


class SymbolOperators(unittest.TestCase):
    """a page that draws its + = − in upright Symbol, as Word's MathType does, has the reading's set there
    (`symbol_operators`; held-out lib:2ffb2566c9f4 p78: 37 glyph and style findings against CMR's and CMSY's). The
    fixture: mathptmx, its operators declared from Symbol"""
    TEXT = "A line of text above the display."
    DISP = "x+y=z-w+(a-b)"

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-symbol-ops-")
        d = cls.tmp.name
        with open(os.path.join(d, "page.tex"), "w") as fh:
            fh.write("\\documentclass{article}\\usepackage{mathptmx}\\DeclareSymbolFont{psyop}{U}{psy}{m}{n}"
                     "\\DeclareMathSymbol{+}{\\mathbin}{psyop}{\"2B}\\DeclareMathSymbol{=}{\\mathrel}{psyop}{\"3D}"
                     "\\DeclareMathSymbol{-}{\\mathbin}{psyop}{\"2D}\\pagestyle{empty}\\begin{document}\\noindent "
                     + cls.TEXT + "\\[" + cls.DISP + "\\]\\noindent " + cls.TEXT + "\\end{document}\n")
        subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                       capture_output=True, check=True)
        cls.pdf = os.path.join(d, "page.pdf")
        x = subprocess.run(["pdftotext", "-bbox-layout", cls.pdf, "-"], capture_output=True, text=True, check=True).stdout
        cls.boxes = [tuple(float(v) for v in m) for m in LINE_BOX.findall(x)]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    run_judge = UndeclaredPageScripts.run_judge
    findings = UndeclaredPageScripts.findings

    def test_the_page_draws_them_in_symbol(self):
        self.assertEqual(len(self.boxes), 3, self.boxes)
        pre = judge.font_preamble(self.pdf, 1)[1]
        for d in ("{+}{\\mathbin}{inkopsym}", "{=}{\\mathrel}{inkopsym}", "{-}{\\mathbin}{inkopsym}"):
            self.assertIn(d, pre)
        self.assertNotIn("{(}", pre, "its ( ) are CMR's, as mathptmx sets them")

    def test_its_operators_read_right_have_no_finding(self):
        res, out = self.run_judge("right", self.DISP)
        self.assertEqual(res["glyph"] + res["style"] + res["a_unpaired"] + res["b_unpaired"], 0, self.findings(out))

    def test_a_wrong_operator_stays_a_finding(self):
        res, out = self.run_judge("wrong", self.DISP.replace("x+y", "x-y"))
        self.assertGreaterEqual(res["glyph"] + res["a_unpaired"] + res["b_unpaired"], 1, self.findings(out))

    def test_the_count_decides_per_operator(self):
        ops = {("StandardSymL", "+"): 3, ("CMR10", "+"): 3, ("SymbolMT", "="): 2, ("CMR10", "="): 1,
               ("StandardSymL-Slant_167", "\u2212"): 5}
        got = judge.symbol_operators(ops)
        self.assertEqual(len(got), 1)
        self.assertIn("{=}{\\mathrel}{inkopsym}{\"3D}", got[0])
        self.assertNotIn("{+}", got[0], "a tie: not more than the others")
        self.assertNotIn("{-}", got[0], "slanted Symbol is not upright")
        self.assertEqual(judge.symbol_operators({("CMR10", "+"): 4}), [])
        paren = judge.symbol_operators({("Symbol", "("): 2})[0]
        self.assertIn("\\DeclareMathDelimiter{(}{\\mathopen}{inkopsym}{\"28}{largesymbols}{\"00}", paren)


class ScannedPageUndecidedByInk(unittest.TestCase):
    """a page that draws no text, only a picture of it under an invisible text layer (OCR over a scan): a glyph
    finding with the page's own character is undecided by ink (`no_drawn_text`, `undecided_ink`), since the scan's ink
    against a re-render cannot tell a right reading from a wrong one; another character stays a glyph finding, and a
    born page is judged as before. The fixture's scan is its born page at 75 dpi, whose stairs a re-render does not
    have, as a real scan's noise and typeface (board: 20,091 such findings on 9 scanned pages, all three readings)"""
    TEXT = ["Measured in the scan of a page, the ink is not the font.",
            "Every glyph of this line is read right by the reading.",
            "A third line of plain text closes the scanned page."]
    RIGHT, LAYER = "glyph", "gfyph"     # the scan's word, and its text layer's OCR of it

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-scanned-")
        d = cls.tmp.name
        body = "\\\\\n".join(cls.TEXT)
        head = "\\documentclass{article}\\usepackage[margin=2cm]{geometry}\\pagestyle{empty}\\setlength\\parindent{0pt}"
        with open(os.path.join(d, "born.tex"), "w") as fh:
            fh.write(head + "\\begin{document}" + body + "\\end{document}\n")
        run = lambda *a: subprocess.run(list(a), cwd=d, capture_output=True, check=True)
        run("pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "born.tex")
        run("pdftoppm", "-r", "75", "-png", "-singlefile", "born.pdf", "scan")
        with open(os.path.join(d, "page.tex"), "w") as fh:
            fh.write(head + "\\usepackage{graphicx,eso-pic}\\begin{document}\\AddToShipoutPictureBG*{\\includegraphics"
                     "[width=\\paperwidth,height=\\paperheight]{scan.png}}\\pdfliteral direct{3 Tr}" + body
                     + "\\end{document}\n")
        run("pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex")
        with open(os.path.join(d, "ocr.tex"), "w") as fh:    # the same scan, its text layer with an OCR error
            fh.write(head + "\\usepackage{graphicx,eso-pic}\\begin{document}\\AddToShipoutPictureBG*{\\includegraphics"
                     "[width=\\paperwidth,height=\\paperheight]{scan.png}}\\pdfliteral direct{3 Tr}"
                     + body.replace(cls.RIGHT, cls.LAYER) + "\\end{document}\n")
        run("pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "ocr.tex")
        cls.ocr = os.path.join(d, "ocr.pdf")
        cls.born, cls.pdf = os.path.join(d, "born.pdf"), os.path.join(d, "page.pdf")
        x = subprocess.run(["pdftotext", "-bbox-layout", cls.born, "-"], capture_output=True, text=True, check=True).stdout
        cls.boxes = [tuple(float(v) for v in m) for m in LINE_BOX.findall(x)]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_judge(self, pdf, name, texts, route="glyph", peers=()):
        d = os.path.join(self.tmp.name, name)
        os.makedirs(d)
        wpt, hpt = judge.page_size(pdf, 1)
        k = 200 / 72

        def write(fn, ts):
            lines = [{"type": "text", "text": t, "region": RowsMatchedAsRows.region(b, k)} for t, b in zip(ts, self.boxes)]
            with open(os.path.join(d, fn), "w") as fh:
                json.dump({"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k),
                                      "lines": lines}]}, fh)
            return os.path.join(d, fn)
        lj = write("r.lines.json", texts)
        pj = [write("peer%d.lines.json" % n, ts) for n, ts in enumerate(peers)]
        out = io.StringIO()
        return judge.judge(pdf, 1, lj, os.path.join(d, "w"), out=out, route=route, peers=pj), out.getvalue()

    def ocr_findings(self, out):
        return [ln.split()[2:4] + ln.split()[-1:] for ln in out.splitlines()
                if ln.startswith("G ") and ln.split()[2] != ln.split()[3] and ln.split()[-1] in ("g", "u")]

    def test_the_ocr_page_has_the_layer_error(self):
        self.assertIn("gfyph", "".join(c[0] for c in judge.chars(self.ocr, 1, 1)[0]))
        self.assertFalse(judge.trace(self.ocr, 1, 1).get(1, []))

    def test_a_right_reading_alone_is_charged_the_layers_error(self):
        res, out = self.run_judge(self.ocr, "ocr-alone", self.TEXT)
        self.assertEqual(self.ocr_findings(out), [["f", "l", "g"]], out[-1500:])

    def test_a_peer_reading_the_same_makes_it_undecided(self):
        res, out = self.run_judge(self.ocr, "ocr-peer", self.TEXT, peers=[self.TEXT])
        self.assertEqual(self.ocr_findings(out), [["f", "l", "u"]], out[-1500:])
        self.assertEqual(res["glyph"], 0)

    def test_the_render_route_takes_the_peer_likewise(self):
        res, out = self.run_judge(self.ocr, "ocr-render", self.TEXT, route="render", peers=[self.TEXT])
        self.assertIn(["f", "l", "u"], self.ocr_findings(out), out[-1500:])
        self.assertEqual(res["glyph"], 0)

    def test_a_peer_reading_another_character_leaves_it_a_finding(self):
        other = [self.TEXT[0], self.TEXT[1].replace("glyph", "gtyph"), self.TEXT[2]]
        res, out = self.run_judge(self.ocr, "ocr-other", self.TEXT, peers=[other])
        self.assertEqual(self.ocr_findings(out), [["f", "l", "g"]], out[-1500:])

    def test_a_peer_agreeing_with_the_layer_leaves_it_a_finding(self):
        layer = [self.TEXT[0], self.TEXT[1].replace("glyph", "gfyph"), self.TEXT[2]]
        res, out = self.run_judge(self.ocr, "ocr-layer", self.TEXT, peers=[layer, self.TEXT[:1] + ["x"] + self.TEXT[2:]])
        self.assertEqual(self.ocr_findings(out), [["f", "l", "g"]], out[-1500:])

    def test_on_a_born_page_peers_change_nothing(self):
        wrong = [self.TEXT[0], self.TEXT[1].replace("glyph", "gfyph"), self.TEXT[2]]
        res, out = self.run_judge(self.born, "born-peer", wrong, peers=[wrong])
        self.assertEqual(res["undecided_ink"], 0)
        self.assertGreaterEqual(res["glyph"], 1)

    def test_the_page_draws_no_text(self):
        self.assertEqual(len(self.boxes), 3, self.boxes)
        tr = judge.trace(self.pdf, 1, 1).get(1, [])
        self.assertFalse(tr, "its text is invisible")
        self.assertTrue(judge.trace(self.born, 1, 1).get(1, []), "the born page fills its text")
        self.assertTrue(judge.no_drawn_text(judge.chars(self.pdf, 1, 1)[0], tr))
        self.assertFalse(judge.no_drawn_text([], tr), "a page with no characters is no scan")

    def test_a_right_reading_is_undecided_not_wrong(self):
        res, out = self.run_judge(self.pdf, "right", self.TEXT)
        self.assertGreaterEqual(res["undecided_ink"], 5, out[-1500:])
        self.assertEqual(res["glyph"], 0, [ln for ln in out.splitlines() if ln.startswith("G ") and ln.endswith(" g")])

    def test_a_wrong_letter_stays_a_glyph_finding(self):
        res, out = self.run_judge(self.pdf, "wrong", [self.TEXT[0], self.TEXT[1].replace("glyph", "gfyph"), self.TEXT[2]])
        self.assertGreaterEqual(res["glyph"], 1, out[-1500:])

    def test_the_render_route_likewise(self):
        res, out = self.run_judge(self.pdf, "render", self.TEXT, route="render")
        self.assertGreaterEqual(res["undecided_ink"], 5, out[-1500:])
        self.assertEqual(res["glyph"], 0)

    def test_a_lost_bold_stays_a_style_finding(self):
        res, out = self.run_judge(self.pdf, "bold", [self.TEXT[0], self.TEXT[1].replace("glyph", "\\textbf{glyph}"),
                                                    self.TEXT[2]])
        self.assertGreaterEqual(res["style"], 1, [ln for ln in out.splitlines() if ln.startswith("G ") and " glyph " in ln][:3])

    def test_a_born_page_keeps_its_same_character_findings(self):
        """the right characters at the wrong size: glyph findings of the page's own characters, which only a scan's
        page makes undecided"""
        res, out = self.run_judge(self.born, "size", [self.TEXT[0], self.TEXT[1].replace("glyph", "{\\Large glyph}"),
                                                     self.TEXT[2]])
        same = [ln for ln in out.splitlines() if ln.startswith("G ") and ln.split()[2] == ln.split()[3]
                and ln.endswith(" g")]
        self.assertGreaterEqual(len(same), 1, out[-1500:])
        self.assertEqual(res["undecided_ink"], 0)

    def test_the_born_page_is_judged_as_before(self):
        res, out = self.run_judge(self.born, "born", [self.TEXT[0], self.TEXT[1].replace("glyph", "gfyph"), self.TEXT[2]])
        self.assertEqual(res["undecided_ink"], 0)
        self.assertGreaterEqual(res["glyph"], 1)


class DesignSizeScriptsDoNotVote(unittest.TestCase):
    """a script set from a font of discrete design sizes at its design size (\\mathsf's cmss8 at 8 pt under mathpazo's
    7.6) does not vote for the page's script size (`at_design_size`): eqlists-26's 15 T1 records of arxiv.2002.06055,
    exact on a375f15 and inexact on 5fd1714, where 8 CMSS8 glyphs outvoted Palladio's X at 7.572 bp 8 to 2 and every
    Palladio script was set at 8 pt. The fixture is that page's kind: mathpazo, MnSymbol, no size declared"""
    DISP = ("1^{\\mathsf{co}}_X = (1_X)^{\\mathsf{op}} \\in \\mathsf{B}(X,X)^{\\mathsf{op}} = \\mathsf{B}^{\\mathsf{co}}"
            "(X,X),\\quad \\phi_{F'_1}\\phi_{Q_2}")

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-design-size-")
        d = cls.tmp.name
        with open(os.path.join(d, "page.tex"), "w") as fh:
            fh.write("\\documentclass{article}\\usepackage{mathpazo}\\usepackage{MnSymbol}\\pagestyle{empty}"
                     "\\begin{document}\\[" + cls.DISP + "\\]\\end{document}\n")
        subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                       capture_output=True, check=True)
        cls.pdf = os.path.join(d, "page.pdf")
        x = subprocess.run(["pdftotext", "-bbox-layout", cls.pdf, "-"], capture_output=True, text=True, check=True).stdout
        bs = [tuple(float(v) for v in m) for m in LINE_BOX.findall(x)]
        cls.boxes = [(min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs))]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_page_draws_cmss8_at_its_design_size_beside_smaller_scripts(self):
        ac = judge.chars(self.pdf, 1, 1)[0]
        sizes = {(c[7].split("+")[-1], round(c[8], 2)) for c in ac}
        self.assertIn(("CMSS8", 7.97), sizes)
        self.assertTrue(any(f.startswith("URWPalladioL-Ital") and z < 7.7 for f, z in sizes), sorted(sizes))
        self.assertGreaterEqual(sum(1 for c in ac if judge.at_design_size(c)), 5)
        self.assertFalse(any(judge.at_design_size(c) for c in ac if "Palladio" in c[7]))

    def test_a_right_reading_alone_is_exact(self):
        d = os.path.join(self.tmp.name, "right")
        os.makedirs(d)
        wpt, hpt = judge.page_size(self.pdf, 1)
        k = 200 / 72
        lj = os.path.join(d, "r.lines.json")
        with open(lj, "w") as fh:
            json.dump({"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k),
                                  "lines": [{"type": "math", "text": "\\[" + self.DISP + "\\]",
                                             "region": RowsMatchedAsRows.region(self.boxes[0], k)}]}]}, fh)
        out = io.StringIO()
        res = judge.judge(self.pdf, 1, lj, os.path.join(d, "w"), out=out, route="glyph")
        self.declared = "".join(open(f).read() for f in glob.glob(os.path.join(d, "w", "**", "*.tex"), recursive=True))
        got = [ln.split()[2:4] + ln.split()[11:12] for ln in out.getvalue().splitlines()
               if ln.startswith("G ") and ln.split()[-1] in ("g", "s")]
        self.assertEqual(res["glyph"] + res["style"], 0, got)

    def test_the_design_size_test_reads_the_name(self):
        g = lambda font, bp: ("x", 0, 0, 0, 0, 0, 0, font, bp)
        self.assertTrue(judge.at_design_size(g("ABCDEF+CMSS8", 7.97)))
        self.assertTrue(judge.at_design_size(g("LMRoman7-Regular", 6.97)))
        self.assertFalse(judge.at_design_size(g("CMSS8", 7.57)), "cmss8 scaled to another size votes")
        self.assertFalse(judge.at_design_size(g("URWPalladioL-Ital", 7.57)))
        self.assertFalse(judge.at_design_size(g("TimesNewRomanPSMT", 7.0)))


class ScriptscriptsAreNoScriptSize(unittest.TestCase):
    """on a page that declares no maths sizes, TeX's own scriptscript size is never declared as a line's script size
    (`line_math_sizes`): eqlists-26's T1 records of arxiv.2002.06055, 15 exact on 0bb2fad and 9 inexact on 5fd1714,
    where mathpazo's nested scripts at 6 pt outvoted the scripts' 7.6 ("nested", p96's aligned display), or voted
    alone because the scripts were \\mathsf at cmss8's design size, which does not vote ("alone", p101's
    \\phi_{\\mathsf{dom}_G}). Both were declared as 10 pt's script size, and every script was set at 6"""
    DISP = {"nested": ("\\begin{aligned}&\\bigl(\\phi_{F'_1} * 1_{\\phi_{Q_2}\\phi_{\\mathsf{cod} _{F_1}}}\\bigr) "
                       "\\bigl(1_{\\phi_{\\mathsf{dom} _{F'_1}}\\phi_{Q_2}} * \\phi_{F_1}\\bigr)\\\\ &= "
                       "\\bigl(1_{\\phi_{\\mathsf{cod} _{F'_1}}\\phi_{Q_2}} *\\phi_{F_1}\\bigr) \\bigl(\\phi_{F'_1}* "
                       "1_{\\phi_{Q_2}\\phi_{\\mathsf{dom} _{F_1}}}\\bigr).\\end{aligned}"),
            "alone": ("\\phi_{\\mathsf{dom}_G} = \\phi_{\\mathsf{dom}_{G_1}},\\quad \\phi_{\\mathsf{cod}_G} = "
                      "\\phi_{\\mathsf{cod}_{G_n}},\\quad \\phi_{\\mathsf{dom}_H} = \\phi_{\\mathsf{cod}_K}")}

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-scriptscripts-")
        cls.pdf, cls.boxes = {}, {}
        for name, disp in cls.DISP.items():
            d = os.path.join(cls.tmp.name, name)
            os.makedirs(d)
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass{article}\\usepackage{amsmath}\\usepackage{mathpazo}\\usepackage{MnSymbol}"
                         "\\pagestyle{empty}\\begin{document}\\[" + disp + "\\]\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            cls.pdf[name] = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", cls.pdf[name], "-"], capture_output=True, text=True,
                               check=True).stdout
            bs = [tuple(float(v) for v in m) for m in LINE_BOX.findall(x)]
            cls.boxes[name] = (min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs),
                               max(b[3] for b in bs))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def read(self, name):
        d = tempfile.mkdtemp(dir=self.tmp.name)
        wpt, hpt = judge.page_size(self.pdf[name], 1)
        k = 200 / 72
        lj = os.path.join(d, "r.lines.json")
        with open(lj, "w") as fh:
            json.dump({"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k),
                                  "lines": [{"type": "math", "text": "\\[" + self.DISP[name] + "\\]",
                                             "region": RowsMatchedAsRows.region(self.boxes[name], k)}]}]}, fh)
        out = io.StringIO()
        res = judge.judge(self.pdf[name], 1, lj, os.path.join(d, "w"), out=out, route="glyph")
        tex = "".join(open(f).read() for f in glob.glob(os.path.join(d, "w", "**", "*.tex"), recursive=True))
        got = [ln.split()[2:4] + ln.split()[11:12] for ln in out.getvalue().splitlines()
               if ln.startswith("G ") and ln.split()[-1] in ("g", "s")]
        return res, got, tex

    def test_the_pages_scriptscripts_are_tex_s_own_and_vote(self):
        for name in self.DISP:
            ac = judge.chars(self.pdf[name], 1, 1)[0]
            sizes = collections.Counter(round(c[8], 2) for c in ac if "Palladio" in c[7] or "PazoMath" in c[7])
            self.assertGreaterEqual(sizes[5.98], judge.LINE_SCRIPT_VOTES, (name, sizes))
            self.assertEqual(judge.tex_script_sizes(10.0, "\\usepackage{mathpazo}"), (7.6, 6))
        ac = judge.chars(self.pdf["nested"], 1, 1)[0]
        n = collections.Counter(round(c[8], 2) for c in ac if "Palladio" in c[7] or "PazoMath" in c[7])
        self.assertGreater(n[5.98], n[7.57], "the nested page's scriptscripts outnumber its scripts")

    def test_a_right_reading_is_exact_and_declares_no_size(self):
        for name in self.DISP:
            res, got, tex = self.read(name)
            self.assertEqual(res["glyph"] + res["style"], 0, (name, got))
            self.assertNotIn("\\DeclareMathSizes{10.0000}{10.0000}{6}", tex, name)

    def test_a_script_size_tex_does_not_set_is_still_declared(self):
        lines = [{"type": "math", "text": "\\(x\\)"}]
        cs = [("x", 8 * i, 10, 8 * i, 5, 8 * i + 5, 10, "URWPalladioL-Ital", 9.96) for i in range(4)]
        cs += [("a", 5 + 4 * i, 13, 5 + 4 * i, 9, 8 + 4 * i, 13, "URWPalladioL-Ital", 5.78) for i in range(6)]
        got = judge.line_math_sizes(lines, [cs], [9.96], "", "\\usepackage{mathpazo}")
        self.assertIn("\\DeclareMathSizes{10.0000}{10.0000}{5.8}", got)
        cs6 = [c[:8] + (5.98,) if c[8] < 9 else c for c in cs]
        self.assertEqual(judge.line_math_sizes(lines, [cs6], [9.96], "", "\\usepackage{mathpazo}"), "")

    def test_which_pages_take_line_sizes_and_by_which_table(self):
        page = "\\DeclareMathSizes{9.0000}{9.0000}{7.6}{4.5}"
        self.assertIs(judge.line_sizes_table("cm", {}, ""), True, "a page a family sets: LaTeX's table")
        self.assertIs(judge.line_sizes_table("cm", {"MinionPro-It": "inkown"}, page), True)
        self.assertIs(judge.line_sizes_table("unmapped", {"MinionPro-It": "inkown"}, page), False,
                      "set in its own programs, its sizes declared: its own ratio (outside fncom-16-1078150 p5)")
        self.assertIsNone(judge.line_sizes_table("unmapped", {}, page), "a stand-in page")
        self.assertIsNone(judge.line_sizes_table("unmapped", {"MinionPro-It": "inkown"}, ""), "no own sizes")

    def test_a_page_set_in_its_own_programs_takes_its_own_ratio(self):
        # outside fncom-16-1078150 p5: an 8 pt display's scripts at 6.77 bp, 0.85 of it, as 7.6 under its 9 pt body;
        # 8 pt is LaTeX's, and 0.85 outside LaTeX's ratios, so the line took LaTeX's 6 pt (`tex_table`)
        lines = [{"type": "math", "text": "\\(x\\)"}]
        cs = [("x", 8 * i, 10, 8 * i, 5, 8 * i + 5, 10, "MinionPro-It", 7.97) for i in range(4)]
        cs += [("k", 5 + 4 * i, 13, 5 + 4 * i, 9, 8 + 4 * i, 13, "MinionPro-It", 6.77) for i in range(6)]
        page = "\\DeclareMathSizes{9.0000}{9.0000}{7.6}{4.5}"
        self.assertEqual(judge.line_math_sizes(lines, [cs], [7.97], page), "", "a TeX page: LaTeX's table row")
        got = judge.line_math_sizes(lines, [cs], [7.97], page, tex_table=False)
        self.assertIn("\\DeclareMathSizes{8.0000}{8.0000}{6.8}", got)
        far = [c[:8] + (5.98,) if c[8] < 7 else c for c in cs]          # 0.75: not the page's own 0.84
        self.assertEqual(judge.line_math_sizes(lines, [far], [7.97], page, tex_table=False), "")


class FakeSmallCapsDoNotVote(unittest.TestCase):
    """PSNFSS's faked small capitals (Times: ptmrc8t draws ptmr8r at 0.8) do not vote for their line's size
    (`fake_small_caps`): held-out lib:8dc6142e3c71 p10, a Times bibliography whose author names are \\textsc, had its
    lines set at the small capitals' 6.4 pt for the page's 8, and 226 glyph findings on the right characters. The
    fixture is that line, its small capitals outnumbering the rest; beside it a line of \\footnotesize capitals with no
    full capital before them in their words, which are a size of their own"""
    SC = "[DVPSH14] \\textsc{Diamanti} O., \\textsc{Vaxman} A., \\textsc{Panozzo} D., \\textsc{Sorkine}-"
    CAPS = "[DVPSH14] DIAMANTI O., VAXMAN A., PANOZZO D., SORKINE-"
    SMALL = "Word {\\footnotesize ABCDE FGHIJ KLMNO PQRST}"
    # a heading's run: one full capital, then small capitals over four words (open page 2ffb87b2-18, pdfdrill-85)
    RUN = "\\textsc{Minimal rational curve with} more"

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-small-caps-")
        cls.pdf, cls.boxes = {}, {}
        for name, body in (("sc", cls.SC), ("small", cls.SMALL), ("run", cls.RUN)):
            d = os.path.join(cls.tmp.name, name)
            os.makedirs(d)
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass{article}\\usepackage[T1]{fontenc}\\usepackage{times}\\pagestyle{empty}"
                         "\\begin{document}\\noindent " + body + "\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            cls.pdf[name] = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", cls.pdf[name], "-"], capture_output=True, text=True,
                               check=True).stdout
            cls.boxes[name] = [tuple(float(v) for v in m) for m in LINE_BOX.findall(x)]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def read(self, name, text):
        d = tempfile.mkdtemp(dir=self.tmp.name)
        wpt, hpt = judge.page_size(self.pdf[name], 1)
        k = 200 / 72
        lj = os.path.join(d, "r.lines.json")
        with open(lj, "w") as fh:
            json.dump({"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k),
                                  "lines": [{"type": "text", "text": text,
                                             "region": RowsMatchedAsRows.region(self.boxes[name][0], k)}]}]}, fh)
        out = io.StringIO()
        res = judge.judge(self.pdf[name], 1, lj, os.path.join(d, "w"), out=out, route="glyph")
        got = [ln.split()[2:4] for ln in out.getvalue().splitlines() if ln.startswith("G ") and ln.split()[-1] == "g"]
        return res, got

    def test_the_small_capitals_outnumber_the_line_and_are_found(self):
        ac = judge.chars(self.pdf["sc"], 1, 1)[0]
        sizes = collections.Counter(round(c[8], 2) for c in ac if c[0].isalpha())
        (small, n), = [(z, n) for z, n in sizes.items() if z < 9]
        self.assertGreater(n, sizes[9.96])
        self.assertAlmostEqual(small / 9.96, judge.SMALL_CAPS, places=2)
        sc = judge.fake_small_caps(ac)
        self.assertEqual({ac[i][0] for i in sc}, set("IAMNTXZOKRE"))
        self.assertEqual(len(sc), n)
        self.assertAlmostEqual(judge.line_size(ac, [True] * len(ac), False, 9.96), 9.96, places=2)

    def test_a_right_reading_is_exact(self):
        res, got = self.read("sc", self.SC)
        self.assertEqual(res["glyph"] + res["style"] + res["resized"], 0, got)

    def test_full_capitals_for_small_ones_stay_findings(self):
        res, got = self.read("sc", self.CAPS)
        self.assertGreaterEqual(res["glyph"], 20, got)

    def test_footnote_capitals_after_a_space_are_their_own_size(self):
        ac = judge.chars(self.pdf["small"], 1, 1)[0]
        self.assertEqual(judge.fake_small_caps(ac), set())
        z = judge.line_size(ac, [True] * len(ac), False, 9.96)
        self.assertLess(z, 9)

    def test_a_run_goes_on_across_its_words(self):
        ac = judge.chars(self.pdf["run"], 1, 1)[0]
        sc = judge.fake_small_caps(ac)
        self.assertEqual("".join(ac[i][0] for i in sorted(sc, key=lambda i: ac[i][3])), "INIMALRATIONALCURVEWITH")
        self.assertAlmostEqual(judge.line_size(ac, [True] * len(ac), False, 9.96), 9.96, places=2)
        res, got = self.read("run", self.RUN)
        self.assertEqual(res["glyph"] + res["style"] + res["resized"], 0, got)

    def test_the_rule_reads_font_word_and_ratio(self):
        g = lambda ch, x0, x1, bp, font="F", y=10: (ch, x0, y, x0, y - 8, x1, y, font, bp)
        self.assertEqual(judge.fake_small_caps([g("D", 0, 7, 10), g("I", 7, 10, 8), g("A", 10, 16, 8)]), {1, 2})
        self.assertEqual(judge.fake_small_caps([g("D", 0, 7, 10), g("I", 7, 10, 8, "G")]), set(), "another font")
        self.assertEqual(judge.fake_small_caps([g("D", 0, 7, 10), g("I", 10, 13, 8)]), set(), "after a space")
        self.assertEqual(judge.fake_small_caps([g("d", 0, 7, 10), g("I", 7, 10, 8)]), set(), "after a lower case")
        self.assertEqual(judge.fake_small_caps([g("D", 0, 7, 10), g("i", 7, 10, 8)]), set(), "a lower case")
        self.assertEqual(judge.fake_small_caps([g("D", 0, 7, 10), g("I", 7, 10, 9)]), set(), "at 0.9")
        self.assertEqual(judge.fake_small_caps([g("D", 0, 7, 10), g("I", 7, 10, 8, y=6)]), set(), "a superscript")
        self.assertEqual(judge.fake_small_caps([g("D", 0, 7, 10), g("I", 7, 10, 8), g("A", 10, 15, 6.4)]), {1},
                         "a small capital's own 0.8 is not one")
        run = [g("D", 0, 7, 10), g("I", 7, 10, 8), g("A", 10, 16, 8)]
        self.assertEqual(judge.fake_small_caps(run + [g("B", 19, 25, 8)]), {1, 2, 3}, "the run's next word")
        self.assertEqual(judge.fake_small_caps(run + [g("B", 23, 29, 8)]), {1, 2}, "past a word space")
        self.assertEqual(judge.fake_small_caps(run + [g("B", 19, 25, 10)]), {1, 2}, "a full capital ends the run")
        self.assertEqual(judge.fake_small_caps(run + [g("B", 19, 25, 8, "G")]), {1, 2}, "another font")


class TextInATheoremBody(unittest.TestCase):
    """a formula's \\text in a theorem body is italic, as LaTeX sets it there (`italic_context`; eqlists-26 and the
    coordinator 2026-12-16: 65 T1 rectangles, 486 letters set upright). The page decides: the same lines on an
    upright page stay upright, and an italic heading over an upright display sets nothing"""
    INLINE = "\\textbf{Theorem 1.} \\textit{Every graph has} \\(n \\text{ vertices}\\) \\textit{here.}"
    PLAIN = "Every graph has \\(n \\text{ vertices}\\) here."
    DISPLAY = "\\[x=y \\text{ for all } z\\]"
    PAGES = {"thm": ("\\begin{theorem}Every graph has $n \\text{ vertices}$ here.\\[x=y \\text{ for all } z\\]"
                     "\\end{theorem}"),
             "plain": "\\noindent Every graph has $n \\text{ vertices}$ here.\\[x=y \\text{ for all } z\\]",
             "heading": "\\noindent\\textit{An italic heading line above}\\[x=y \\text{ for all } z\\]",
             "upright": ("\\noindent Every graph we study in this short note has $n$ vertices and $m$ edges here."
                         "\\[x=y \\textit{ for all } z\\]"),
             "short": "\\begin{center}\\textit{Note}\\end{center}\\[x=y \\textit{ for all } z\\]",
             "pazo": ("\\begin{theorem}Every graph we study has many edges.\\end{theorem}"
                      "\\[fA= \\bigcap_{x\\in A}ax \\qquad\\text{and}\\qquad gB=\\bigcap_{y\\in B} by\\]")}
    #: eqlists-26's T1 records on 3cf4cdc (arxiv.2004.05631v1 p126): mathpazo, whose maths italic is a text face, a
    #: display after an italic theorem, its \\text{and} upright
    PAZO = "fA= \\bigcap_{x\\in A}ax \\qquad\\text{and}\\qquad gB=\\bigcap_{y\\in B} by"
    PRE = {"pazo": "\\usepackage{mathpazo}"}

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-theorem-text-")
        cls.pdf, cls.boxes = {}, {}
        for name, body in cls.PAGES.items():
            d = os.path.join(cls.tmp.name, name)
            os.makedirs(d)
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass{article}\\usepackage{amsmath,amsthm}" + cls.PRE.get(name, "")
                         + "\\newtheorem{theorem}{Theorem}\\pagestyle{empty}\\begin{document}" + body
                         + "\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            cls.pdf[name] = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", cls.pdf[name], "-"], capture_output=True, text=True,
                               check=True).stdout
            cls.boxes[name] = [tuple(float(v) for v in m) for m in LINE_BOX.findall(x)]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_judge(self, page, name, first, display, kind="text"):
        d = os.path.join(self.tmp.name, page, name)
        os.makedirs(d)
        pdf, b = self.pdf[page], self.boxes[page]
        wpt, hpt = judge.page_size(pdf, 1)
        k = 200 / 72
        region = RowsMatchedAsRows.region
        lines = [{"type": kind, "text": first, "region": region(b[0], k)},
                 {"type": "math", "text": display, "region": region(b[1], k)}]
        lj = os.path.join(d, "r.lines.json")
        with open(lj, "w") as fh:
            json.dump({"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k),
                                  "lines": lines}]}, fh)
        out = io.StringIO()
        res = judge.judge(pdf, 1, lj, os.path.join(d, "w"), out=out, route="glyph")
        return res, out.getvalue()

    def findings(self, out):
        return [ln.split()[1:4] + ln.split()[9:12] + ln.split()[-1:] for ln in out.splitlines()
                if ln.startswith("G ") and ln.split()[-1] != "-"]

    def bad(self, res):
        return res["glyph"] + res["style"] + res["a_unpaired"] + res["b_unpaired"]

    def test_the_fixtures_have_two_lines_each(self):
        for page in self.PAGES:
            if page != "pazo":                       # (its display is several boxes: its region is their union)
                self.assertEqual(len(self.boxes[page]), 2, (page, self.boxes[page]))
        thm = {c[7].split("+")[-1] for c in judge.chars(self.pdf["thm"], 1, 1)[0] if c[0] == "v"}
        self.assertEqual(thm, {"CMTI10"}, "the theorem body's \\text is italic")

    def test_a_theorem_bodys_text_read_as_text_is_exact(self):
        res, out = self.run_judge("thm", "right", self.INLINE, self.DISPLAY)
        self.assertEqual(self.bad(res), 0, self.findings(out))

    def test_on_an_upright_page_it_stays_upright(self):
        res, out = self.run_judge("plain", "right", self.PLAIN, self.DISPLAY)
        self.assertEqual(self.bad(res), 0, self.findings(out))

    def test_an_italic_heading_over_an_upright_display_sets_nothing(self):
        for kind in ("section_header", "text"):
            res, out = self.run_judge("heading", "right-" + kind, "\\textit{An italic heading line above}",
                                      self.DISPLAY, kind)
            self.assertEqual(self.bad(res), 0, (kind, self.findings(out)))

    def test_a_wrong_word_or_mathrm_stays_a_finding(self):
        res, out = self.run_judge("thm", "wrong", self.INLINE, "\\[x=y \\text{ for any } z\\]")
        self.assertIn(["L1", "l", "n"], [f[:3] for f in self.findings(out)])
        res, out = self.run_judge("thm", "mathrm", self.INLINE, "\\[x=y \\mathrm{ for all } z\\]")
        self.assertGreaterEqual(res["style"] + res["glyph"], 3, self.findings(out))

    def test_the_context_comes_from_the_page(self):
        g = lambda f: ("a", 0, 0, 0, 0, 0, 0, f, 10)
        ital, up = [g("CMTI10")] * 12, [g("CMR10")] * 12
        disp, text, head = {"type": "math"}, {"type": "text"}, {"type": "section_header"}
        self.assertTrue(judge.italic_context(1, [text, disp], [ital, ital]))
        self.assertFalse(judge.italic_context(1, [text, disp], [up, ital]), "upright text above")
        self.assertFalse(judge.italic_context(1, [head, disp], [ital, ital]), "a heading above")
        self.assertFalse(judge.italic_context(1, [text, disp], [ital, up]), "its own letters upright")
        self.assertTrue(judge.italic_context(0, [text], [ital]))
        self.assertFalse(judge.italic_context(0, [text], [ital[:2]]), "too few letters")
        self.assertFalse(judge.italic_context(1, [text, disp], [ital[:9], ital]), "too few above")
        maths = [g("CMR10")] * 4 + [g("CMMI10")] * 8                         # upright prose, maths italic letters
        self.assertFalse(judge.italic_context(0, [text], [maths]), "maths italic is no italic context")

    def test_the_lines_text_words_decide_and_textrm_is_one(self):
        # eqlists 2026-12-21: \\textrm keeps the shape as \\text does (13 rectangles, 51 letters); the line's own test is
        # the page's shape of its \\text words where it has them, not its upright \\mathrm or \\operatorname beside them
        # (arxiv.2110.11150 p7: 3 of 6 italic)
        self.assertTrue(judge.TEXT_IN_MATHS.search("x \\textrm{if} y"))
        self.assertEqual(judge.italic_text_in_maths("\\(x \\textrm{ if } y\\)"), "\\(x \\textrm{\\itshape{} if } y\\)")
        g = lambda ch, x, f: (ch, x, 0, x, 0, x + 1, 0, f, 10)
        word = [g(c, k, "CMTI10") for k, c in enumerate("forall")]
        op = [g(c, 10 + k, "CMR10") for k, c in enumerate("supexpdim")]       # \\sup \\exp \\dim, upright
        text = {"type": "text"}
        self.assertTrue(judge.italic_context(0, [text], [word + op], t="x \\text{ for all } y \\sup"))
        self.assertTrue(judge.italic_context(0, [text], [word + op], t="x \\textrm{forall} y"))
        self.assertFalse(judge.italic_context(0, [text], [word + op], t="x \\mbox{dim} y"), "its \\text word upright")
        self.assertFalse(judge.italic_context(0, [text], [word + op], t="x y"), "no \\text word: the line's share")

    def test_a_rectangles_context_is_the_nearest_page_line_above(self):
        # eqlists 2026-12-21: a theorem beginning a line above, the band's upright paragraph and heading outvoted it
        # (arxiv.1407.4737 p3: band 30 of 177 italic)
        g = lambda y, f: ("a", 0, y, 0, y - 7, 5, y, f, 10)
        near = [g(100, "CMTI10")] * 6
        far = [g(y, "CMR10") for y in (88, 76, 64, 52) for _ in range(12)]
        self.assertTrue(judge.italic_line_above(near + far))
        self.assertFalse(judge.italic_line_above([g(100, "CMR10")] * 6 + far))
        self.assertTrue(judge.italic_line_above([g(100, "CMMI10")] * 9 + [g(100, "CMTI10")] * 4
                                                + [g(88, "CMTI10")] * 6 + far[12:]),
                        "a line of maths letters (no text face) and fewer than 5 is passed over")
        self.assertFalse(judge.italic_line_above([]), "nothing above: no context")

    def run_alone(self, page, name, display):
        """the display judged alone, as rects.py judges a rectangle: a reading of one math line"""
        d = os.path.join(self.tmp.name, page, name)
        os.makedirs(d)
        pdf, b = self.pdf[page], self.boxes[page]
        wpt, hpt = judge.page_size(pdf, 1)
        k = 200 / 72
        lj = os.path.join(d, "r.lines.json")
        with open(lj, "w") as fh:
            json.dump({"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k),
                                  "lines": [{"type": "math", "text": display,
                                             "region": RowsMatchedAsRows.region(b[1], k)}]}]}, fh)
        out = io.StringIO()
        return judge.judge(pdf, 1, lj, os.path.join(d, "w"), out=out, route="glyph"), out.getvalue()

    def test_an_upright_text_the_page_draws_in_a_display_stays_upright(self):
        """the display's own \\text{and}, drawn upright, decides against the italic theorem above it and the
        mathpazo maths italic around it; on main (3cf4cdc) it was set italic, 3 glyph findings"""
        pdf, bs = self.pdf["pazo"], self.boxes["pazo"]
        d = os.path.join(self.tmp.name, "pazo", "alone")
        os.makedirs(d)
        wpt, hpt = judge.page_size(pdf, 1)
        k = 200 / 72
        disp = bs[1:]
        box = (min(b[0] for b in disp), min(b[1] for b in disp), max(b[2] for b in disp), max(b[3] for b in disp))
        lj = os.path.join(d, "r.lines.json")
        with open(lj, "w") as fh:
            json.dump({"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k),
                                  "lines": [{"type": "math", "text": "\\[" + self.PAZO + "\\]",
                                             "region": RowsMatchedAsRows.region(box, k)}]}]}, fh)
        out = io.StringIO()
        res = judge.judge(pdf, 1, lj, os.path.join(d, "w"), out=out, route="glyph")
        self.assertEqual(res["glyph"] + res["style"], 0, self.findings(out.getvalue()))
        ac = judge.chars(pdf, 1, 1)[0]
        cs = [c for c in ac if c[4] > bs[0][3]]
        self.assertEqual(judge.text_words_shape("\\[" + self.PAZO + "\\]", cs), (0, 3))
        it, n = judge.italic_share(cs)
        self.assertGreater(2 * it, n, "its maths italic is a text face: the line's letters read italic")
        it, n = judge.italic_share([c for c in ac if c[6] <= bs[0][3]])
        self.assertTrue(n >= 10 and 2 * it > n, "an italic theorem above")

    def test_the_text_words_read_the_pages_shape(self):
        g = lambda ch, x, font: (ch, x, 10, x, 2, x + 4, 10, font, 10.0)
        up = [g("a", 60, "URWPalladioL-Roma"), g("n", 64, "URWPalladioL-Roma"), g("d", 68, "URWPalladioL-Roma")]
        it = [g(c[0], c[3], "URWPalladioL-Ital") for c in up]
        self.assertEqual(judge.text_words_shape("x\\text{and}y", up), (0, 3))
        self.assertEqual(judge.text_words_shape("x\\text{and}y", it), (3, 3))
        self.assertEqual(judge.text_words_shape("x\\text{or}y", up), (0, 0), "another word")
        self.assertEqual(judge.text_words_shape("x\\mathrm{and}y", up), (0, 0), "no \\text")
        text, disp = {"type": "text"}, {"type": "math"}
        ital = [g(c, 4 * k, "URWPalladioL-Ital") for k, c in enumerate("everygraphhas")]
        self.assertFalse(judge.italic_context(1, [text, disp], [ital, ital + up], t="x\\text{and}y"))
        self.assertTrue(judge.italic_context(1, [text, disp], [ital, ital + it], t="x\\text{and}y"))

    def test_a_rectangle_judged_alone_takes_the_pages_text_above_it(self):
        """eqlists-26's T1 rectangles: no text line in the reading, the page's own text above decides (the page's other
        line is unpaired by design here: a rectangle is judged alone, so only glyph and style findings count)"""
        res, out = self.run_alone("thm", "alone", self.DISPLAY)
        self.assertEqual(res["glyph"] + res["style"], 0, self.findings(out))

    def test_alone_on_an_upright_page_or_under_an_italic_heading_it_stays_upright(self):
        for page in ("plain", "heading"):
            res, out = self.run_alone(page, "alone", self.DISPLAY)
            self.assertEqual(res["glyph"] + res["style"], 0, (page, self.findings(out)))

    def test_alone_under_upright_prose_an_upright_reading_of_italic_text_stays_a_finding(self):
        """the band decides by its letters: under upright prose a \\text the page set italic is the reading's error"""
        ac = judge.chars(self.pdf["upright"], 1, 1)[0]
        band = judge.page_above(ac, [v * judge.S for v in self.boxes["upright"][1]], 10.0)
        self.assertGreaterEqual(judge.italic_share(band)[1], 10, "the prose above spans the display")
        res, out = self.run_alone("upright", "alone", self.DISPLAY)
        self.assertGreaterEqual(res["glyph"] + res["style"], 3, self.findings(out))   # in maths a lost italic is a
                                                                                       # glyph finding (maths_style)

    def test_alone_under_a_few_italic_letters_it_stays_upright(self):
        """four italic letters above are no theorem body (the band needs 10): the reading's upright \\text stays a
        finding where the page set it italic"""
        ac = judge.chars(self.pdf["short"], 1, 1)[0]
        band = judge.page_above(ac, [v * judge.S for v in self.boxes["short"][1]], 10.0)
        self.assertEqual(judge.italic_share(band), (4, 4))
        res, out = self.run_alone("short", "alone", self.DISPLAY)
        self.assertGreaterEqual(res["glyph"] + res["style"], 3, self.findings(out))

    def test_the_band_above_is_the_pages_text_over_the_line(self):
        ac = judge.chars(self.pdf["thm"], 1, 1)[0]
        b = [v * judge.S for v in self.boxes["thm"][1]]
        got = "".join(c[0] for c in judge.page_above(ac, b, 10.0))
        self.assertIn("vertices", got)
        self.assertNotIn("for", got, "the line's own glyphs are not above it")
        self.assertEqual(judge.page_above(ac, b, 0.5), [], "a band under a line high holds no line above")

    def test_a_wrong_word_or_mathrm_stays_a_finding(self):
        res, out = self.run_judge("thm", "wrong", self.INLINE, "\\[x=y \\text{ for any } z\\]")
        self.assertIn(["L1", "l", "n"], [f[:3] for f in self.findings(out)])
        res, out = self.run_judge("thm", "mathrm", self.INLINE, "\\[x=y \\mathrm{ for all } z\\]")
        self.assertGreaterEqual(res["style"] + res["glyph"], 3, self.findings(out))

    def test_the_context_comes_from_the_page(self):
        g = lambda f: ("a", 0, 0, 0, 0, 0, 0, f, 10)
        ital, up = [g("CMTI10")] * 12, [g("CMR10")] * 12
        disp, text, head = {"type": "math"}, {"type": "text"}, {"type": "section_header"}
        self.assertTrue(judge.italic_context(1, [text, disp], [ital, ital]))
        self.assertFalse(judge.italic_context(1, [text, disp], [up, ital]), "upright text above")
        self.assertFalse(judge.italic_context(1, [head, disp], [ital, ital]), "a heading above")
        self.assertFalse(judge.italic_context(1, [text, disp], [ital, up]), "its own letters upright")
        self.assertTrue(judge.italic_context(0, [text], [ital]))
        self.assertFalse(judge.italic_context(0, [text], [ital[:2]]), "too few letters")
        self.assertFalse(judge.italic_context(1, [text, disp], [ital[:9], ital]), "too few above")
        maths = [g("CMR10")] * 4 + [g("CMMI10")] * 8                         # upright prose, maths italic letters
        self.assertFalse(judge.italic_context(0, [text], [maths]), "maths italic is no italic context")


class OneScriptAlphabet(unittest.TestCase):
    """a page that draws its script capitals in one face other than CMSY and none in CMSY: a reading's \\mathcal is
    set in that face, since a reader cannot know which alphabet command the author named (`script_preamble`; the
    coordinator 2026-12-16: arxiv.2103.01507's \\mathstscr in STIX script, the board's EUSM10 pages). A page that also
    draws capitals in CMSY has two alphabets, and its \\mathcal stays CMSY's"""
    TEXT = "A line of text above the display."
    PAGES = {"euler": ("\\usepackage[mathscr]{eucal}", "\\mathscr{F}+\\mathscr{M}=\\mathscr{E}(x)"),
             "stix": ("\\DeclareFontEncoding{LS1}{}{}\\DeclareFontSubstitution{LS1}{stixscr}{m}{n}"
                      "\\DeclareMathAlphabet{\\mathstscr}{LS1}{stixscr}{m}{n}",
                      "\\mathstscr{F}+\\mathstscr{M}=\\mathstscr{E}(x)"),
             "two": ("\\usepackage[mathscr]{eucal}", "\\mathcal{A}+\\mathscr{F}=\\mathscr{M}(x)")}

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-one-script-")
        cls.pdf, cls.boxes = {}, {}
        for name, (pkg, disp) in cls.PAGES.items():
            d = os.path.join(cls.tmp.name, name)
            os.makedirs(d)
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass{article}" + pkg + "\\pagestyle{empty}\\begin{document}\\noindent " + cls.TEXT
                         + "\\[" + disp + "\\]\\noindent " + cls.TEXT + "\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            cls.pdf[name] = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", cls.pdf[name], "-"], capture_output=True, text=True,
                               check=True).stdout
            cls.boxes[name] = [tuple(float(v) for v in m) for m in LINE_BOX.findall(x)]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_judge(self, page, name, disp):
        d = os.path.join(self.tmp.name, page, name)
        os.makedirs(d)
        pdf, b = self.pdf[page], self.boxes[page]
        wpt, hpt = judge.page_size(pdf, 1)
        k = 200 / 72
        region = RowsMatchedAsRows.region
        lines = [{"type": "text", "text": self.TEXT, "region": region(b[0], k)},
                 {"type": "math", "text": "\\[" + disp + "\\]", "region": region(b[1], k)},
                 {"type": "text", "text": self.TEXT, "region": region(b[2], k)}]
        lj = os.path.join(d, "r.lines.json")
        with open(lj, "w") as fh:
            json.dump({"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k),
                                  "lines": lines}]}, fh)
        out = io.StringIO()
        res = judge.judge(pdf, 1, lj, os.path.join(d, "w"), out=out, route="glyph")
        return res, out.getvalue()

    def findings(self, out):
        return [ln.split()[2:4] + ln.split()[11:12] for ln in out.splitlines() if ln.startswith("G ") and ln.split()[-1] != "-"]

    def bad(self, res):
        return res["glyph"] + res["a_unpaired"] + res["b_unpaired"]

    def test_the_fixtures_draw_their_faces(self):
        for page, face in (("euler", "EUSM10"), ("stix", "STIXMathScript"), ("two", "EUSM10")):
            names = {judge.PREFIX.sub("", c[7].split("+")[-1]) for c in judge.chars(self.pdf[page], 1, 1)[0]}
            self.assertTrue(any(face in n for n in names), (page, names))
            self.assertEqual(len(self.boxes[page]), 3, self.boxes[page])
        self.assertTrue(any(c[7].endswith("CMSY10") for c in judge.chars(self.pdf["two"], 1, 1)[0]))

    def test_a_mathcal_reading_of_one_script_alphabet_is_exact(self):
        for page in ("euler", "stix"):
            res, out = self.run_judge(page, "cal", "\\mathcal{F}+\\mathcal{M}=\\mathcal{E}(x)")
            self.assertEqual(self.bad(res), 0, (page, self.findings(out)))

    def test_plain_capitals_or_a_wrong_letter_stay_findings(self):
        for page in ("euler", "stix"):
            res, out = self.run_judge(page, "plain", "F+M=E(x)")
            self.assertGreaterEqual(res["glyph"], 3, (page, self.findings(out)))
            res, out = self.run_judge(page, "wrong", "\\mathcal{F}+\\mathcal{N}=\\mathcal{E}(x)")
            self.assertIn("N", [f[1] for f in self.findings(out)], page)        # (STIX's page names its M U+2133)

    def test_two_alphabets_keep_mathcal_in_cmsy(self):
        res, out = self.run_judge("two", "right", "\\mathcal{A}+\\mathscr{F}=\\mathscr{M}(x)")
        self.assertEqual(self.bad(res), 0, self.findings(out))
        res, out = self.run_judge("two", "cal", "\\mathcal{A}+\\mathcal{F}=\\mathcal{M}(x)")
        self.assertGreaterEqual(res["glyph"], 2, self.findings(out))

    def test_the_preamble_names_the_one_face(self):
        sp = judge.script_preamble
        self.assertEqual(sp(["EUSM10", "CMR10"], False), [judge.SCR_EUS, judge.SCR_EUS.replace("mathscr", "mathcal")])
        self.assertEqual(sp(["EUSM10", "CMR10"], True), [judge.SCR_EUS], "capitals in CMSY too")
        self.assertEqual(sp(["STIXMathScript-Regular", "CMR10"], False),
                         [judge.SCR_STIX, r"\DeclareMathAlphabet{\mathcal}{LS1}{stixscr}{m}{n}"])
        self.assertEqual(sp(["STIXMathScript-Regular", "EUSM10"], False), [judge.SCR_EUS], "two script faces")
        self.assertEqual(sp(["rsfs10", "CMR10"], False), [r"\DeclareMathAlphabet{\mathcal}{U}{rsfs}{m}{n}"])


class ScaledDisplayScripts(unittest.TestCase):
    """an 11 pt page's display the author scaled (\\scalebox{0.9}) is set at its printed size, which no
    \\DeclareMathSizes names: its scripts took LaTeX's \\defaultscriptratio, 0.7, against the page's 8/10.95
    (`line_math_sizes`; eqlists' S kind, arxiv.2010.00989 p5)"""
    TEXT = "A line of text above two displays."
    PLAIN = "x_{i}+y_{j}+z_{k}+a_{n}+b_{m}+c_{p}=d_{q}"
    SCALED = "u_{ab}+v_{cd}+w_{ef}+x_{gh}+y_{kl}=z_{mn}"

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-scaled-display-")
        d = cls.tmp.name
        with open(os.path.join(d, "page.tex"), "w") as fh:
            fh.write("\\documentclass[11pt]{article}\\usepackage{graphicx}\\pagestyle{empty}\\begin{document}\\noindent "
                     + cls.TEXT + "\\[" + cls.PLAIN + "\\]\\[\\scalebox{0.88}{$" + cls.SCALED + "$}\\]\\noindent " + cls.TEXT
                     + "\\end{document}\n")
        subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                       capture_output=True, check=True)
        cls.pdf = os.path.join(d, "page.pdf")
        x = subprocess.run(["pdftotext", "-bbox-layout", cls.pdf, "-"], capture_output=True, text=True, check=True).stdout
        cls.boxes = [tuple(float(v) for v in m) for m in LINE_BOX.findall(x)]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_judge(self, name, plain, scaled):
        d = os.path.join(self.tmp.name, name)
        os.makedirs(d)
        wpt, hpt = judge.page_size(self.pdf, 1)
        k = 200 / 72
        b = self.boxes
        region = RowsMatchedAsRows.region
        lines = [{"type": "text", "text": self.TEXT, "region": region(b[0], k)},
                 {"type": "math", "text": "\\[" + plain + "\\]", "region": region(b[1], k)},
                 {"type": "math", "text": "\\[" + scaled + "\\]", "region": region(b[2], k)},
                 {"type": "text", "text": self.TEXT, "region": region(b[3], k)}]
        lj = os.path.join(d, "r.lines.json")
        with open(lj, "w") as fh:
            json.dump({"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k),
                                  "lines": lines}]}, fh)
        out = io.StringIO()
        res = judge.judge(self.pdf, 1, lj, os.path.join(d, "w"), out=out, route="glyph")
        return res, out.getvalue()

    def findings(self, out):
        return [ln.split()[2:4] + ln.split()[11:12] for ln in out.splitlines() if ln.startswith("G ") and ln.split()[-1] != "-"]

    def test_the_fixture_has_a_scaled_display(self):
        self.assertEqual(len(self.boxes), 4, self.boxes)
        ac = judge.chars(self.pdf, 1, 1)[0]
        sizes = collections.Counter(round(c[8], 2) for c in ac)
        self.assertIn(10.91, sizes)
        self.assertTrue(any(abs(z - 0.88 * 10.91) < 0.05 for z in sizes), sizes)
        self.assertIn("\\DeclareMathSizes", judge.math_sizes(ac), "the page declares its own sizes")

    def scripts_as_set(self, name):
        """the reading's script sizes over its line size in the scaled display's snippet, as set"""
        pdf = os.path.join(self.tmp.name, name, "w", "lines.pdf")
        out = collections.Counter()
        for page in judge.chars(pdf, 1, 99, marked=True):
            body = max((round(c[8], 2) for c in page), default=0)              # its scripts outnumber its base glyphs
            if abs(body - 0.88 * 10.91) < 0.1:
                out.update(round(c[8] / body, 3) for c in page if c[8] < 0.9 * body)
        return out

    def test_the_scaled_displays_scripts_are_set_at_the_pages_ratio(self):
        res, out = self.run_judge("right", self.PLAIN, self.SCALED)
        got = self.scripts_as_set("right")
        self.assertGreaterEqual(sum(got.values()), 12, got)
        self.assertTrue(all(abs(r - 8 / 10.95) < 0.005 for r in got), got)    # LaTeX's 0.7 is 0.031 off
        self.assertEqual((res["a_unpaired"], res["b_unpaired"]), (0, 0))

    def test_a_wrong_subscript_there_stays_a_finding(self):
        res, out = self.run_judge("wrong", self.PLAIN, self.SCALED.replace("x_{gh}", "x_{gk}"))
        self.assertIn(["h", "k", "CMMI8"], self.findings(out))

    def test_a_line_sizes_own_scripts_are_declared(self):
        g = lambda x, y, z: ("x", x, y, x, y - 0.7 * z, x + 0.5 * z, y, "CMMI10", z)
        body = [g(10 * n, 100, 9.6) for n in range(8)]
        subs = [g(10 * n + 5, 102, 7.01) for n in range(5)]                   # 2 bp below its base: a subscript
        maths = {"type": "math", "text": "\\[x\\]"}
        got = judge.line_math_sizes([maths], [body + subs], [9.6], "")
        self.assertEqual(got, r"\DeclareMathSizes{%.4f}{%.4f}{7.04}{5.03}" % ((judge.set_size(9.6),) * 2))
        self.assertEqual(judge.line_math_sizes([maths], [body + subs], [9.6], "", "\\usepackage{mathptmx}"),
                         r"\DeclareMathSizes{%.4f}{%.4f}{7.04}{5.71}" % ((judge.set_size(9.6),) * 2), "its package's share")
        page = r"\DeclareMathSizes{10.9500}{10.9500}{8}{6}"
        self.assertEqual(judge.line_math_sizes([maths], [body + subs], [9.6], page),
                         page.replace("10.9500", "%.4f" % judge.set_size(9.6)).replace("{8}{6}", "{7.04}{5.28}"),
                         "the page's own share")
        self.assertEqual(judge.line_math_sizes([maths], [body + subs[:4]], [9.6], ""), "", "4 votes are too few")
        subsub = [g(10 * n + 7, 103, 5.0) for n in range(3)]                   # three below its scripts: their own size
        self.assertEqual(judge.line_math_sizes([maths], [body + subs + subsub], [9.6], ""),
                         r"\DeclareMathSizes{%.4f}{%.4f}{7.04}{5.02}" % ((judge.set_size(9.6),) * 2))
        ten = [g(10 * n, 100, 9.96) for n in range(8)] + [g(10 * n + 5, 102, 7.97) for n in range(5)]
        page = r"\DeclareMathSizes{10.9500}{10.9500}{8}{6}"
        self.assertEqual(judge.line_math_sizes([maths], [ten], [9.96], page), "", "LaTeX's 10 pt row")
        word = [g(10 * n, 100, 9.96) for n in range(8)] + [g(10 * n + 5, 102, 5.78) for n in range(5)]
        self.assertEqual(judge.line_math_sizes([maths], [word], [9.96], "", "\\usepackage{mathptmx}"),
                         r"\DeclareMathSizes{10.0000}{10.0000}{5.8}{4.7}", "1b: no page sizes, MathType's 0.58")
        row = lambda z, s1: [g(10 * n, 100, z) for n in range(8)] + [g(10 * n + 5, 100 + 0.2 * z, s1) for n in range(5)]
        self.assertEqual(judge.line_math_sizes([maths], [row(10.91, 7.97)], [10.91], ""), "", "LaTeX's 10.95 row: 8")
        self.assertEqual(judge.line_math_sizes([maths], [row(8.97, 5.98)], [8.97], ""), "", "LaTeX's 9 pt row: 6")
        self.assertNotEqual(judge.line_math_sizes([maths], [row(8.97, 6.97)], [8.97], ""), "", "7 at 9 pt is not")
        self.assertEqual(judge.line_math_sizes([maths], [row(8.97, 6.97)], [8.97], "", "\\usepackage{mathptmx}"), "",
                         "mathptmx's 9 pt row: 7")
        below = [g(10 * n, 100, 9.6) for n in range(8)] + [g(10 * n + 5, 100 + 12, 7.01) for n in range(5)]
        self.assertEqual(judge.line_math_sizes([maths], [below], [9.6], ""), "", "a line below, not a script")
        turned = ([g(100 + 0.5 * n, 100 + 7 * n, 9.6) for n in range(8)]
                  + [g(100.1 + 0.5 * n, 102.5 + 7 * n, 7.01) for n in range(5)])   # each 2.5 off its own base
        self.assertEqual(judge.line_math_sizes([maths], [turned], [9.6], ""), "", "a turned line")
        split = body + [g(10 * n + 5, 102, 7.006) for n in range(3)] + [g(10 * n + 6, 102, 7.014) for n in range(3)]
        self.assertIn("{7.04}", judge.line_math_sizes([maths], [split], [9.6], ""), "7.006 and 7.014 are one size")
        low = [g(10 * n, 100, 9.96) for n in range(8)] + [g(10 * n + 5, 102, 5.48) for n in range(5)]
        self.assertEqual(judge.line_math_sizes([maths], [low], [9.96], ""), "", "0.55: below MathType's")
        big = [g(10 * n + 3, 96, 0.95 * 9.6) for n in range(6)]                # raised, nearly its size: no vote
        self.assertIn("{7.04}", judge.line_math_sizes([maths], [body + subs + big], [9.6], ""))
        usual = [g(10 * n + 5, 102, 0.7 * 9.6) for n in range(5)]                # LaTeX's own 0.7: nothing to declare
        self.assertEqual(judge.line_math_sizes([maths], [body + usual], [9.6], ""), "")
        raised = [g(10 * n + 5, 98, 8.4) for n in range(5)]                    # 0.875 of the line: no script size
        self.assertEqual(judge.line_math_sizes([maths], [body + raised], [9.6], ""), "")
        edge = [g(10 * n + 5, 98, 0.83 * 9.6) for n in range(5)]                # LaTeX's 6 pt row: 5/6
        self.assertNotEqual(judge.line_math_sizes([maths], [body + edge], [9.6], ""), "")
        level = [g(10 * n + 5, 100, 7.01) for n in range(5)]                   # on the base line: smaller text
        self.assertEqual(judge.line_math_sizes([maths], [body + level], [9.6], ""), "")
        named = r"\DeclareMathSizes{%.4f}{%.4f}{7}{5}" % ((judge.set_size(9.6),) * 2)
        self.assertEqual(judge.line_math_sizes([maths], [body + subs], [9.6], named), "", "the page's own")
        self.assertEqual(judge.line_math_sizes([{"type": "text", "text": "x"}], [body + subs], [9.6], ""), "")


class OwnFaceBesideTeXFamily(unittest.TestCase):
    """a named face TeX has no copy of is set from the page's own program also where the page's main family is TeX's
    own (ownfont.preamble): held-out lib:5fd87021b5be p166's LinotypeAperto headings on a CM page (ours 80 glyph
    findings -> 45), lib:2ffb2566c9f4 p78's OfficinaSans-Bold on a Times page (49 -> 12). A nameless face (F7, a
    figure's CIDFont+F1) is not taken. The fixture: Bera Sans renamed InkHeadSans and F7, headings on a CM page"""
    HEAD = "Results of the second experiment"
    FIG = "Figure label words"
    BODY = "We measured the time each reader took to finish a whole page of mixed text."

    @classmethod
    def setUpClass(cls):
        src = subprocess.run(["kpsewhich", "fvsr8a.pfb"], capture_output=True, text=True).stdout.strip()
        if not src:
            raise unittest.SkipTest("needs Bera Sans (fvsr8a.pfb)")
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-own-beside-")
        d = cls.tmp.name
        for name, fn in (("InkHeadSans", "inkhead"), ("F7", "inkfseven")):
            subprocess.run(["fontforge", "-lang=ff", "-c", 'Open($1); SetFontNames("%s", "%s", "%s"); Generate("%s.pfb")'
                            % (name, name, name, fn), src], cwd=d, capture_output=True, check=True)
            subprocess.run(["afm2tfm", fn + ".afm", fn + ".tfm"], cwd=d, capture_output=True, check=True)
        with open(os.path.join(d, "page.tex"), "w") as fh:
            fh.write("\\documentclass[10pt]{article}\\pagestyle{empty}"
                     "\\pdfmapline{+inkhead InkHeadSans <inkhead.pfb}\\pdfmapline{+inkfseven F7 <inkfseven.pfb}"
                     "\\font\\head=inkhead at 12pt \\font\\fig=inkfseven at 10pt "
                     "\\begin{document}\\noindent{\\head " + cls.HEAD + "}\\par\\noindent " + cls.BODY
                     + "\\par\\noindent{\\fig " + cls.FIG + "}\\par\\noindent " + cls.BODY + "\\end{document}\n")
        subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                       capture_output=True, check=True)
        cls.pdf = os.path.join(d, "page.pdf")
        x = subprocess.run(["pdftotext", "-bbox-layout", cls.pdf, "-"], capture_output=True, text=True, check=True).stdout
        cls.boxes = [tuple(float(v) for v in m) for m in LINE_BOX.findall(x)]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_judge(self, name, texts):
        """by pdflatex, as the pages it is for are set (their formulas): the setter sets a page in its one family"""
        d = os.path.join(self.tmp.name, name)
        os.makedirs(d)
        wpt, hpt = judge.page_size(self.pdf, 1)
        k = 200 / 72
        lines = [{"type": "text", "text": t, "region": RowsMatchedAsRows.region(b, k)} for t, b in zip(texts, self.boxes)]
        lj = os.path.join(d, "r.lines.json")
        with open(lj, "w") as fh:
            json.dump({"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k),
                                  "lines": lines}]}, fh)
        out = io.StringIO()
        res = judge.judge(self.pdf, 1, lj, os.path.join(d, "w"), out=out, route="glyph", setter=False)
        return res, out.getvalue()

    def findings(self, out, font):
        return [ln.split()[2:4] for ln in out.splitlines() if ln.startswith("G ") and ln.split()[-1] in ("g", "s")
                and ln.split()[11].endswith(font)]

    def test_the_fixture_is_a_cm_page_with_two_faces_beside(self):
        self.assertEqual(len(self.boxes), 4)
        self.assertEqual(judge.font_preamble(self.pdf, 1)[0], "cm")
        names = {c[7].split("+")[-1] for c in judge.chars(self.pdf, 1, 1)[0]}
        self.assertTrue({"InkHeadSans", "F7"} <= names, names)

    def test_the_named_face_is_the_pages_own_and_the_nameless_is_not(self):
        res, out = self.run_judge("right", [self.HEAD, self.BODY, self.FIG, self.BODY])
        head = next(ln for ln in out.splitlines() if ln.startswith("# page"))
        self.assertTrue(head.endswith("own: InkHeadSans"), head)  # not F7, not the page's own CM
        self.assertEqual(self.findings(out, "InkHeadSans"), [])
        self.assertGreaterEqual(len(self.findings(out, "F7")), 5, "the nameless face stays in the page's family")

    def test_a_wrong_letter_in_the_heading_stays_a_finding(self):
        res, out = self.run_judge("wrong", [self.HEAD.replace("second", "sccond"), self.BODY, self.FIG, self.BODY])
        self.assertIn(["e", "c"], self.findings(out, "InkHeadSans"))


class TypewriterInThePagesOwnProgram(unittest.TestCase):
    """a typewriter face TeX has no copy of is set from the page's own program even where the text face is TeX's
    (held-out lib:53c1befd6df2 p231: Times with Adobe's Courier Std, set in Nimbus Mono, ours 60 glyph findings of the
    same character). A whole line in it takes it as JudgeOwnFonts' lines do, written \\texttt or not; an inline
    \\texttt only through the reading's \\texttt. The fixture: Bera Mono's program renamed CourierStd, a design neither
    Nimbus Mono nor cmtt is"""
    RIGHT = ["The command \\texttt{define(f,5)} sets the fifth derivative of the function here,",
             "\\texttt{solve(f(x),x,interval(0,10),steps(100))} $x^{2}$",  # a line in it, and a formula
             "\\texttt{xrange}=\\texttt{[0,8],yrange}=\\texttt{[-1,3],}"]  # its = not in the program: the page's Times

    @classmethod
    def setUpClass(cls):
        src = subprocess.run(["kpsewhich", "fvmr8a.pfb"], capture_output=True, text=True).stdout.strip()
        if not src:
            raise unittest.SkipTest("needs Bera Mono (fvmr8a.pfb)")
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-tt-")
        d = cls.tmp.name
        subprocess.run(["fontforge", "-lang=ff", "-c", 'Open($1); SetFontNames("CourierStd", "CourierStd", "CourierStd"); '
                        'Select("equal"); Clear(); Generate("courstd.pfb")', src], cwd=d, capture_output=True, check=True)
        subprocess.run(["afm2tfm", "courstd.afm", "courstd.tfm"], cwd=d, capture_output=True, check=True)
        with open(os.path.join(d, "page.tex"), "w") as fh:
            fh.write("\\documentclass[10pt]{article}\\usepackage[margin=2.5cm]{geometry}\\usepackage{times}"
                     "\\pdfmapline{+courstd CourierStd <courstd.pfb}\\DeclareFontFamily{OT1}{cstd}{}"
                     "\\DeclareFontShape{OT1}{cstd}{m}{n}{<-> courstd}{}\\renewcommand\\ttdefault{cstd}\\pagestyle{empty}"
                     "\\begin{document}\\noindent " + "\\par\\noindent ".join(cls.RIGHT).replace("}=", "}{\\rmfamily =}")
                     + "\\end{document}\n")
        subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                       capture_output=True, check=True)
        cls.pdf = os.path.join(d, "page.pdf")
        x = subprocess.run(["pdftotext", "-bbox-layout", cls.pdf, "-"], capture_output=True, text=True, check=True).stdout
        cls.boxes = [tuple(float(v) for v in m) for m in LINE_BOX.findall(x)]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    run_judge = lambda self, name, texts: JudgeSetterTrueType.run_judge(self, name, texts)

    def findings(self, out):
        return [ln.split()[2:4] for ln in out.splitlines() if ln.startswith("G ") and ln.split()[-1] != "-"]

    def test_the_fixture_is_the_pages_kind(self):
        self.assertEqual(len(self.boxes), 3)
        self.assertEqual(judge.font_preamble(self.pdf, 1)[0], "times")

    def test_a_right_reading_has_no_finding(self):
        res, out = self.run_judge("right", self.RIGHT)
        self.assertIn("set by pdflatex", out)
        self.assertEqual(res["glyph"] + res["style"], 0, self.findings(out))
        self.assertEqual((res["a_unpaired"], res["b_unpaired"]), (0, 0), "the = the typewriter has not")

    def test_a_wrong_letter_and_a_lost_texttt_stay_findings(self):
        res, out = self.run_judge("wrong", [self.RIGHT[0].replace("\\texttt{", "{", 1),
                                            self.RIGHT[1].replace("f(x)", "f(y)", 1), self.RIGHT[2]])
        self.assertGreaterEqual(res["glyph"] + res["a_unpaired"], 1, "y for x")
        self.assertGreaterEqual(res["style"], 8, "define(f,5) in a Times line read as roman")

    def test_a_character_the_own_face_lacks_is_set_in_the_pages_tex_face(self):
        """lib:53c1befd6df2 p231: its Courier Std subset has no =, and the reading's = between two \\texttt in a line
        set in it was dropped by TeX, the page's = unpaired in every column"""
        with tempfile.TemporaryDirectory(prefix="test-judge-lacks-") as d:
            with open(os.path.join(d, "Oabc-Mono.afm"), "w") as fh:
                fh.write("StartCharMetrics 3\nC 116 ; WX 600 ; N t ; B 0 0 1 1 ;\nC 49 ; WX 600 ; N one ; B 0 0 1 1 ;\n"
                         "C 40 ; WX 600 ; N parenleft ; B 0 0 1 1 ;\nEndCharMetrics\n")
            pre = ("\\pdfmapline{+Oabc-Mono Oabc-Mono \" T1Encoding ReEncodeFont \" <ec.enc <%s.pfb}\n"
                   "\\DeclareFontShape{T1}{%s}{m}{n}{<-> Oabc-Mono}{}" % (os.path.join(d, "Oabc-Mono"), ownfont.MONO))
            line = "\\texttt{t1(}=\\texttt{t} and $a=b$"
            self.assertEqual(ownfont.lacks(pre, ownfont.MONO, line), "=adn", "plain text only, not the maths")
            self.assertEqual(ownfont.lacks(pre, ownfont.MONO, "\\texttt{t1(}"), "")
            self.assertEqual(ownfont.lacks(pre, "nofamily", line), "", "a face not of the preamble")
            self.assertEqual(ownfont.stand_in(line, "="), "\\texttt{t1(}{\\rmfamily =}\\texttt{t} and $a=b$")
            self.assertEqual(ownfont.stand_in("{\\fontsize{4.5}{5}\\selectfont x}", "45."),
                             "{\\fontsize{4.5}{5}\\selectfont x}", "a command's arguments are no text")

    def test_a_whole_typewriter_line_read_as_plain_text_is_the_pages_typewriter(self):
        # JudgeOwnFonts' rule (coordinator, 2026-12-01), now on a page whose text face is TeX's own too
        res, out = self.run_judge("plain", [self.RIGHT[0], self.RIGHT[1].replace("\\texttt{", "{", 1), self.RIGHT[2]])
        self.assertEqual(res["glyph"] + res["style"], 0, self.findings(out))


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS + ("xelatex",)), "needs " + ", ".join(TOOLS + ("xelatex",)))
class OperatorNamesInTheTextFace(unittest.TestCase):
    """a unicode-math page sets \\ln and \\sin in its text face at the text size, its maths at the maths font's
    (board Chats-5 p6: DejaVuSerif at 10.91 pt beside LatinModernMath at 13.19, every \\ln a glyph finding in either
    column). XeTeX with unicode-math, as the page was made"""
    RIGHT = ["Da $\\ln(1 + x)$ eine Folge ist, gilt $\\sin x \\leq x$ hier.",
             "Wir nutzen die Absch\u00e4tzung $\\ln(1 + x) \\approx x$ f\u00fcr kleine Werte."]

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-opnames-")
        d = cls.tmp.name
        with open(os.path.join(d, "page.tex"), "w") as fh:
            fh.write("\\documentclass[11pt]{article}\\usepackage[margin=2.5cm]{geometry}\\usepackage{unicode-math}"
                     "\\setmainfont{DejaVuSerif.ttf}\\setmathfont{latinmodern-math.otf}[Scale=1.2]\\pagestyle{empty}"
                     "\\begin{document}\\noindent " + "\\par\\noindent ".join(cls.RIGHT) + "\\end{document}\n")
        subprocess.run(["xelatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                       capture_output=True, check=True)
        cls.pdf = os.path.join(d, "page.pdf")
        x = subprocess.run(["pdftotext", "-bbox-layout", cls.pdf, "-"], capture_output=True, text=True, check=True).stdout
        cls.boxes = [tuple(float(v) for v in m) for m in LINE_BOX.findall(x)]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    run_judge = lambda self, name, texts: JudgeSetterTrueType.run_judge(self, name, texts)

    def findings(self, out):
        return [ln.split()[2:4] for ln in out.splitlines() if ln.startswith("G ") and ln.split()[-1] != "-"]

    def test_the_fixture_is_the_pages_kind(self):
        self.assertEqual(len(self.boxes), 2)
        fonts = subprocess.run(["pdffonts", self.pdf], capture_output=True, text=True).stdout
        self.assertIn("DejaVuSerif", fonts)
        self.assertIn("LatinModernMath", fonts)
        self.assertEqual(judge.font_preamble(self.pdf, 1)[0], "dejavuserif")

    def test_a_right_reading_has_no_finding(self):
        res, out = self.run_judge("right", self.RIGHT)
        self.assertEqual(res["glyph"], 0, self.findings(out))

    def test_italic_letters_and_another_operator_stay_findings(self):
        res, out = self.run_judge("wrong", [self.RIGHT[0].replace("\\ln", "ln"), self.RIGHT[1].replace("\\ln", "\\lg")])
        got = self.findings(out)
        self.assertIn(["l", "l"], got, "ln read as two italic letters")
        self.assertIn(["n", "g"], got, "ln read as lg")

    def test_a_cm_page_and_a_classic_maths_page_keep_cms_operators(self):
        self.assertEqual(judge.opnames_preamble("cm", (10.95, 13.06)), "")
        self.assertEqual(judge.opnames_preamble("dejavuserif", None), "")
        got = judge.opnames_preamble("dejavuserif", (10.95, 13.06))
        self.assertIn("s*[0.8384] DejaVuSerif-tlf-t1", got)
        self.assertIn("DejaVuSerif-Bold-tlf-t1", got)


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS + ("xelatex",)), "needs " + ", ".join(TOOLS + ("xelatex",)))
class MathrmInTheTextFace(unittest.TestCase):
    """unicode-math sets \\mathrm in the page's main font, as it sets the operator names (`OPNAMES`; outside Chats-5
    p4: \\mathrm letters set in Latin Modern against the page's DejaVuSerif)"""
    RIGHT = ["Es gilt $I_{\\mathrm{unten}} \\leq x$ und $\\operatorname{Var}(x) \\leq 1$ hier.",
             "Wir setzen $\\mathrm{d}x = y$ für kleine Werte."]
    setUpClass = classmethod(lambda cls: OperatorNamesInTheTextFace.setUpClass.__func__(cls))
    tearDownClass = classmethod(lambda cls: cls.tmp.cleanup())
    run_judge = lambda self, name, texts: JudgeSetterTrueType.run_judge(self, name, texts)
    findings = OperatorNamesInTheTextFace.findings

    def test_a_right_reading_has_no_finding(self):
        res, out = self.run_judge("right", self.RIGHT)
        self.assertEqual(res["glyph"] + res["style"], 0, self.findings(out))

    def test_the_text_size_is_the_texts_on_a_page_of_displays(self):
        """outside Chats-5 p7: 292 LatinModernMath glyphs at 13.14 bp outnumber DejaVuSerif at any one of its sizes
        (255 at 10.8, 252 at 10.91, 148 at 11.0); the maths size was read as the text size"""
        g = lambda f, z: ("x", 0.0, 0.0, 0, 0, 1, 1, f, z)
        ac = [g("ABCDEF+LatinModernMath-Regular", 13.14)] * 292 + [g("DejaVuSerif", 10.8)] * 255 + \
            [g("DejaVuSerif", 10.91)] * 252 + [g("DejaVuSerif", 11.0)] * 148
        t, m = judge.otf_maths(ac)
        self.assertEqual(t, 10.95)
        self.assertAlmostEqual(m * 72 / 72.27, 13.14, delta=0.05)
        # and the maths sizes are declared for that text size, where the text lines find them (p7: for 13.1867)
        self.assertTrue(judge.math_sizes(ac).startswith("\\DeclareMathSizes{10.9500}{13.19}"), judge.math_sizes(ac))
        ac = [g("ABCDEF+LatinModernMath-Regular", 13.14)] * 249 + [g("DejaVuSerif", 11.02)] * 469 + \
            [g("DejaVuSerif", 10.8)] * 437 + [g("DejaVuSerif", 10.91)] * 433
        self.assertAlmostEqual(judge.otf_maths(ac)[1] * 72 / 72.27, 13.14, delta=0.05, msg="text the commonest")

    def test_italic_letters_for_mathrm_stay_findings(self):
        res, out = self.run_judge("wrong", [self.RIGHT[0].replace("\\mathrm{unten}", "unten"), self.RIGHT[1]])
        self.assertGreater(res["glyph"] + res["style"], 0, self.findings(out))


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class JudgeReadingNeeds(unittest.TestCase):
    """a reading's top-level "needs" (pdfdrill, coordinator 2026-12-25: ["bbm"] for \\mathbbm{1}, next to ["mathrsfs"])
    loads each package NEEDS knows for that reading's lines.tex; without it the line fails as undefined, and a name
    NEEDS does not know is not loaded"""
    TEXTS = ["Die Samen keimen bereits bei Temperaturen ab drei Grad.", "Es gilt \\( \\mathbbm{1}_A + x = 20 \\) hier."]

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-needs-")
        d = cls.tmp.name
        with open(os.path.join(d, "page.tex"), "w") as fh:
            fh.write("\\documentclass[11pt]{article}\\usepackage[margin=2.5cm]{geometry}\\usepackage{amsmath,amssymb}"
                     "\\usepackage{bbm}\\pagestyle{empty}\\begin{document}\\noindent " + cls.TEXTS[0] + "\\par\\noindent "
                     "Es gilt $\\mathbbm{1}_A + x = 20$ hier.\\end{document}\n")
        subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                       capture_output=True, check=True)
        cls.pdf = os.path.join(d, "page.pdf")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def judge_with(self, name, needs):
        d = os.path.join(self.tmp.name, name)
        os.makedirs(d)
        x = subprocess.run(["pdftotext", "-bbox-layout", self.pdf, "-"], capture_output=True, text=True, check=True).stdout
        boxes = [tuple(float(v) for v in m) for m in LINE_BOX.findall(x)]
        self.assertEqual(len(boxes), 2)
        wpt, hpt = judge.page_size(self.pdf, 1)
        k = 200 / 72
        lines = [{"type": "text", "text": t, "region": {"top_left_x": int(b[0] * k) - 2, "top_left_y": int(b[1] * k) - 2,
                                                        "width": int((b[2] - b[0]) * k) + 4,
                                                        "height": int((b[3] - b[1]) * k) + 4}}
                 for t, b in zip(self.TEXTS, boxes)]
        doc = {"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k), "lines": lines}]}
        if needs is not None:
            doc["needs"] = needs
        lj = os.path.join(d, "r.lines.json")
        with open(lj, "w") as fh:
            json.dump(doc, fh)
        out = io.StringIO()
        res = judge.judge(self.pdf, 1, lj, os.path.join(d, "w"), out=out, route="glyph")
        return res, out.getvalue()

    def test_bbm_is_loaded_where_the_reading_needs_it(self):
        res, out = self.judge_with("bbm", ["mathrsfs", "bbm"])
        self.assertNotIn("NOT_COMPILED", out)
        self.assertLessEqual(res["a_unpaired"], 1, out)

    def test_without_needs_the_line_is_not_compiled(self):
        res, out = self.judge_with("none", None)
        self.assertIn("NOT_COMPILED Undefined control sequence. \\mathbbm", out)
        self.assertGreater(res["a_unpaired"], 10)

    def test_only_known_names_are_loaded(self):
        self.assertEqual(judge.needs_preamble({"needs": ["bbm", "bbm", "mathrsfs"]}), r"\usepackage{bbm}")
        self.assertEqual(judge.needs_preamble({"needs": ["shellesc", "../x", 3]}), "")
        self.assertEqual(judge.needs_preamble({"needs": "bbm"}), "")
        self.assertEqual(judge.needs_preamble({}), "")


class JudgeReadingNeedsScan(unittest.TestCase):
    """the scan judge compiles a reading's lines with the packages its "needs" names (NEEDS), as the glyph route does"""

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_the_scan_route_compiles_with_the_readings_needs(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-scan-needs-") as d:
            _accent_case(d, "n", JudgeScanRoute.LINE, JudgeScanRoute.LINE)
            lj = os.path.join(d, "n", "r.lines.json")
            with open(lj) as fh:
                doc = json.load(fh)
            doc["needs"] = ["bbm"]
            with open(lj, "w") as fh:
                json.dump(doc, fh)
            pres, real = [], judge.compile_group
            judge.compile_group = lambda jobs, pre, wd, *a, **k: (pres.append(pre), real(jobs, pre, wd, *a, **k))[1]
            try:
                judge.judge(os.path.join(d, "n", "page.pdf"), 1, lj, os.path.join(d, "n", "s"), out=io.StringIO(),
                            route="scan")
            finally:
                judge.compile_group = real
        self.assertEqual(pres, [r"\usepackage{bbm}"])


class TimesTextMathsPackage:
    """a Times page whose maths package resets the text families (judge.TEXT_RESETS): the judge loads it before times,
    which keeps the text; after times the Times body was set in the package's family. MATHS: the page's preamble (the
    package, then times), PKG: the package, MATH: its formula, written as the page has it and as a right reading"""
    MATHS = PKG = MATH = ""
    TEXT = "Die Samen keimen bereits bei Temperaturen ab drei Grad."

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-textreset-")
        d = cls.tmp.name
        with open(os.path.join(d, "times.tex"), "w") as fh:
            fh.write("\\documentclass[11pt]{article}\\usepackage[margin=2.5cm]{geometry}\\usepackage[T1]{fontenc}"
                     + cls.MATHS + "\\pagestyle{empty}\\begin{document}\\noindent " + cls.TEXT + "\\par\\noindent Der "
                     "optimale Bereich liegt bei $" + cls.MATH + "$ Grad.\\end{document}\n")
        subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "times.tex"], cwd=d,
                       capture_output=True, check=True)
        cls.pdf = os.path.join(d, "times.pdf")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_package_comes_before_the_text_family(self):
        fam, pre = judge.font_preamble(self.pdf, 1)
        self.assertEqual(fam, "times")
        self.assertLess(pre.index(self.PKG), pre.index(r"\usepackage{times}"), pre)
        self.assertIn(self.PKG, judge.TEXT_RESETS)

    def test_a_right_reading_has_no_glyph_finding(self):
        pdf, d = self.pdf, os.path.join(self.tmp.name, "w")
        os.makedirs(d)
        x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout
        boxes = [tuple(float(v) for v in m) for m in LINE_BOX.findall(x)]
        self.assertEqual(len(boxes), 2)
        wpt, hpt = judge.page_size(pdf, 1)
        k = 200 / 72
        texts = [self.TEXT, "Der optimale Bereich liegt bei \\( %s \\) Grad." % self.MATH]
        lines = [{"type": "text", "text": t, "region": {"top_left_x": int(b[0] * k) - 2, "top_left_y": int(b[1] * k) - 2,
                                                        "width": int((b[2] - b[0]) * k) + 4,
                                                        "height": int((b[3] - b[1]) * k) + 4}}
                 for t, b in zip(texts, boxes)]
        lj = os.path.join(d, "r.lines.json")
        with open(lj, "w") as fh:
            json.dump({"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k),
                                  "lines": lines}]}, fh)
        out = io.StringIO()
        res = judge.judge(pdf, 1, lj, os.path.join(d, "j"), out=out, route="glyph", setter=True)
        self.assertGreater(res["glyphs"], 80)
        self.assertEqual((res["glyph"], res["a_unpaired"], res["b_unpaired"]), (0, 0, 0),
                         [ln for ln in out.getvalue().splitlines() if ln.startswith("G ") and ln.split()[8] == "1"])


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class JudgeTimesTextLatinModernMaths(TimesTextMathsPackage, unittest.TestCase):
    """open page 2ffb87b2-18 (pdfdrill-85 2026-12-25): NimbusRomNo9L text, LMMathItalic and LMRoman maths; after
    times, lmodern set the Times body in Latin Modern, 822 glyph findings of 1452 on a right reading"""
    MATHS, PKG, MATH = "\\usepackage{lmodern}\\usepackage{times}", judge.LMODERN, "x_1 + y = 20"

    def test_a_latin_modern_page_keeps_it_for_its_text(self):
        d = os.path.join(self.tmp.name, "lm")
        os.makedirs(d)
        with open(os.path.join(d, "lm.tex"), "w") as fh:
            fh.write("\\documentclass[11pt]{article}\\usepackage[T1]{fontenc}\\usepackage{lmodern}\\pagestyle{empty}"
                     "\\begin{document}\\noindent " + self.TEXT + " $x_1 + y = 20$\\end{document}\n")
        subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "lm.tex"], cwd=d,
                       capture_output=True, check=True)
        self.assertEqual(judge.font_preamble(os.path.join(d, "lm.pdf"), 1), ("cm", judge.LMODERN))


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class JudgeTimesTextMathpazoMaths(TimesTextMathsPackage, unittest.TestCase):
    """open page f2-c3024161-33 (pdfdrill-85's worst, 2026-12-25): NimbusRomNo9L text, its \\mathbb in
    PazoMathBlackboardBold; after times, mathpazo set the Times body in Palatino, 1698 glyph findings of 2700"""
    MATHS, PKG, MATH = "\\usepackage{mathpazo}\\usepackage{times}", r"\usepackage{mathpazo}", "\\mathbb{R} + x = 20"


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class JudgeTimesTextTxfontsMaths(TimesTextMathsPackage, unittest.TestCase):
    """NimbusRomNo9L text with txfonts' maths (rtxmi, txsy, txex; held-out lib:1184a1a2e3b8 p290's fonts): after times,
    txfonts set the Times body in its own txr. Its letters are near enough Nimbus that a right reading read 0 glyph
    findings in txr too: here the order is what is held"""
    MATHS, PKG, MATH = "\\usepackage{txfonts}\\usepackage{times}", r"\usepackage{txfonts}", "x_1 + y \\leq 20"


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS + ("ttf2tfm", "kpsewhich")), "needs ttf2tfm and kpsewhich")
class JudgeOwnSecondFaceOnMappedPage(unittest.TestCase):
    """a Times page with a heading in a TrueType face of its own that no TeX family names (open page f1 8c0d36c0-3,
    pdfreader-f2 2026-12-25: Times with IBMPlexSans and Consolas-Bold, simple TrueType from pdfTeX). pdflatex sets that
    line in the page's program (own_line_family); the setter would set it in Times. So the page is pdflatex's for
    every reading, with no formula line too: one line retyped from \\(\\{;\\}\\) to code took it to the setter, and 98
    right IBMPlexSans glyphs became findings. pdfTeX embeds the face as the page does (TrueType, ttf2tfm, a map line)"""
    TEXTS = ["Aufzucht und Pflege", "Die Samen keimen bereits bei Temperaturen ab drei Grad.",
             "Der optimale Bereich liegt zwischen achtzehn und zwanzig Grad."]

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-ownface-")
        d = cls.tmp.name
        ttf = subprocess.run(["kpsewhich", "Quattrocento-Regular.ttf"], capture_output=True, text=True).stdout.strip()
        if not ttf:
            raise unittest.SkipTest("needs Quattrocento-Regular.ttf in the TeX tree")
        subprocess.run(["ttf2tfm", ttf, "-q", "-T", "T1-WGL4.enc", "qtc.tfm"], cwd=d, capture_output=True, check=True)
        cls.pdfs = {}
        for name, head in (("own", "\\noindent{\\head %s}" % cls.TEXTS[0]), ("times", "\\noindent %s" % cls.TEXTS[0])):
            with open(os.path.join(d, name + ".tex"), "w") as fh:
                fh.write("\\documentclass[11pt]{article}\\usepackage[margin=2.5cm]{geometry}\\usepackage{times}"
                         "\\pagestyle{empty}\\pdfmapline{+qtc Quattrocento-Regular <T1-WGL4.enc <%s}"
                         "\\font\\head=qtc at 14pt\\begin{document}%s\\par\\bigskip\\noindent %s\\par\\noindent %s"
                         "\\end{document}\n" % (ttf, head, cls.TEXTS[1], cls.TEXTS[2]))
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", name + ".tex"], cwd=d,
                           capture_output=True, check=True)
            cls.pdfs[name] = os.path.join(d, name + ".pdf")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_judge(self, name):
        pdf, d = self.pdfs[name], os.path.join(self.tmp.name, "w-" + name)
        os.makedirs(d)
        x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout
        boxes = [tuple(float(v) for v in m) for m in LINE_BOX.findall(x)]
        self.assertEqual(len(boxes), 3)
        wpt, hpt = judge.page_size(pdf, 1)
        k = 200 / 72
        lines = [{"type": "text", "text": t, "region": {"top_left_x": int(b[0] * k) - 2, "top_left_y": int(b[1] * k) - 2,
                                                        "width": int((b[2] - b[0]) * k) + 4,
                                                        "height": int((b[3] - b[1]) * k) + 4}}
                 for t, b in zip(self.TEXTS, boxes)]
        lj = os.path.join(d, "r.lines.json")
        with open(lj, "w") as fh:
            json.dump({"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k),
                                  "lines": lines}]}, fh)
        out = io.StringIO()
        res = judge.judge(pdf, 1, lj, os.path.join(d, "w"), out=out, route="glyph", setter=True)
        return res, out.getvalue()

    def test_the_fixture_is_a_times_page_with_its_own_truetype_face(self):
        fonts = subprocess.run(["pdffonts", self.pdfs["own"]], capture_output=True, text=True).stdout
        self.assertRegex(fonts, r"\+Quattrocento +TrueType ")
        self.assertEqual(judge.font_preamble(self.pdfs["own"], 1)[0], "times")

    def test_a_right_reading_is_set_by_pdflatex_in_the_page_face(self):
        res, out = self.run_judge("own")
        first = out.splitlines()[0]
        self.assertIn("own: Quattrocento", first)
        self.assertIn("set by pdflatex", first)
        self.assertNotIn("setter", res)
        self.assertEqual((res["glyphs"], res["glyph"], res["a_unpaired"], res["b_unpaired"]), (118, 0, 0, 0),
                         [ln for ln in out.splitlines() if ln.startswith("G ") and ln.split()[8] == "1"])

    def test_the_same_page_all_in_times_is_still_the_setters(self):
        res, out = self.run_judge("times")
        self.assertIn("set by setter", out.splitlines()[0])
        self.assertEqual(res["glyph"], 0)


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS + ("xelatex",)), "needs " + ", ".join(TOOLS + ("xelatex",)))
class JudgeSetterTrueType(unittest.TestCase):
    """a page in TrueType fonts no TeX family sets (held-out lib:f3fa5addf076 p10, CharisSIL as CID TrueType; DH2017
    p433, Cambria with Arial headings): the setter sets the reading from the page's own programs by glyph id, each
    line in its own family. XeTeX embeds TrueType as those pages do (Type 0, CIDFontType2, Identity-H)"""
    BODY = ["Die Samen keimen bereits bei Temperaturen ab drei Grad.",
            "Der optimale Bereich liegt zwischen achtzehn und zwanzig Grad."]
    HEAD = "Aufzucht und Pflege"
    MORE = ""                                        # TeX before the page's text

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-ttf-")
        d = cls.tmp.name
        with open(os.path.join(d, "page.tex"), "w") as fh:
            fh.write("\\documentclass[11pt]{article}\\usepackage[margin=2.5cm]{geometry}\\usepackage{fontspec}"
                     "\\setmainfont{Quattrocento-Regular.ttf}\\pagestyle{empty}\\begin{document}" + cls.MORE + "\\noindent"
                     "{\\fontspec{Lato-Regular.ttf}\\Large " + cls.HEAD + "}\\par\\bigskip\\noindent "
                     + "\\par\\noindent ".join(cls.BODY) + "\\end{document}\n")
        subprocess.run(["xelatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                       capture_output=True, check=True)
        cls.pdf = os.path.join(d, "page.pdf")
        x = subprocess.run(["pdftotext", "-bbox-layout", cls.pdf, "-"], capture_output=True, text=True, check=True).stdout
        cls.boxes = [tuple(float(v) for v in m) for m in LINE_BOX.findall(x)]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_judge(self, name, texts):
        d = os.path.join(self.tmp.name, name)
        os.makedirs(d)
        wpt, hpt = judge.page_size(self.pdf, 1)
        k = 200 / 72
        lines = [{"type": "text", "text": t, "region": {"top_left_x": int(b[0] * k) - 2, "top_left_y": int(b[1] * k) - 2,
                                                        "width": int((b[2] - b[0]) * k) + 4,
                                                        "height": int((b[3] - b[1]) * k) + 4}}
                 for t, b in zip(texts, self.boxes)]
        lj = os.path.join(d, "r.lines.json")
        with open(lj, "w") as fh:
            json.dump({"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k),
                                  "lines": lines}]}, fh)
        out = io.StringIO()
        res = judge.judge(self.pdf, 1, lj, os.path.join(d, "w"), out=out, route="glyph", setter=True)
        return res, out.getvalue()

    def test_the_fixture_is_unmapped_cid_truetype(self):
        self.assertEqual(len(self.boxes), 3)
        fonts = subprocess.run(["pdffonts", self.pdf], capture_output=True, text=True).stdout
        self.assertIn("CID TrueType", fonts)
        self.assertEqual(judge.font_preamble(self.pdf, 1)[0], "unmapped")

    def test_a_right_reading_is_set_from_the_page_programs(self):
        res, out = self.run_judge("right", [self.HEAD] + self.BODY)
        self.assertIn("set by setter", out)
        self.assertIn("STATUS OK", out)
        self.assertEqual((res["a_unpaired"], res["b_unpaired"]), (0, 0))
        self.assertEqual(res["glyph"], 0, [ln for ln in out.splitlines() if ln.startswith("G ") and ln.split()[8] == "1"])

    def test_a_wrong_letter_is_a_glyph_finding(self):
        res, out = self.run_judge("wrong", [self.HEAD, self.BODY[0].replace("Samen", "Sarnen"), self.BODY[1]])
        self.assertIn("set by setter", out)
        self.assertGreaterEqual(res["glyph"] + res["a_unpaired"] + res["b_unpaired"], 1)

    def test_a_character_outside_the_small_table_has_its_standard_name(self):
        # held-out lib:1ad7028d4990 p312: ours' "(› Kap." had no glyph name, so no fallback, and the page was refused
        # for every column
        self.assertEqual(setter.glyph_name("›", True), "guilsinglright")
        self.assertIsNone(setter.glyph_name("›"), "a mapped page keeps its route")
        self.assertEqual(setter.glyph_name("–"), "endash")
        self.assertEqual(setter.glyph_name("a"), "a")
        self.assertIsNone(setter.glyph_name("\uE000", True))

    def test_truetype_only_where_no_tex_family_sets_the_page(self):
        traced = [("a", "68", 0, 0, "ABCDEF+Quattrocento-Regular", (10, 0, 0, 10))]
        class F:
            def find(self, f): return []
            def truetype(self, f): return "/nonexistent.ttf"
        with tempfile.TemporaryDirectory(prefix="test-judge-ttf-off-") as d:
            self.assertIsNone(setter.build("", traced, F(), ["a"], [10.0], d, lambda f: "", judge.MATHFONT,
                                           collections.Counter()))

    def test_a_truetype_font_traced_by_name_is_not_set(self):
        # DH2017 p433's LucidaGrande-Bold: "four", no glyph id; set by id it raised (int("four"))
        traced = [("4", "four", 0, 0, "ABCDEF+LucidaGrande-Bold", (10, 0, 0, 10))]
        class F:
            def find(self, f): return []
            def truetype(self, f): return "/nonexistent.ttf"
        with tempfile.TemporaryDirectory(prefix="test-judge-ttf-name-") as d:
            self.assertIsNone(setter.build("", traced, F(), ["4"], [10.0], d, lambda f: "", judge.MATHFONT,
                                           collections.Counter(), truetype=True))

    def test_families_by_name(self):
        self.assertEqual({setter.family(n) for n in ("ArialMT", "ABCDEF+Arial-BoldMT", "Arial,Bold")}, {"Arial"})
        self.assertEqual(setter.family("TimesNewRomanPS-ItalicMT"), setter.family("TimesNewRomanPSMT"))
        self.assertNotEqual(setter.family("Cambria"), setter.family("ArialMT"))


class FontsTrueTypeUnit(unittest.TestCase):
    """the glyph route reads a page's TrueType programs by their full names, and only a name one program carries: the
    trace names a glyph by its number in its own subset"""

    def test_by_full_name_and_only_once(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-fonts-") as d:
            for f in ("font-0032-AAAAAA+Times.ttf", "font-0033-AAAAAB+Times.ttf", "font-0040-Arial.ttf",
                      "font-0041-Arial.ttf", "font-0050-GHIJKL+Arial_Bold.ttf"):
                open(os.path.join(d, f), "wb").close()
            f = judge.Fonts("", d, 7, extract=False, truetype=True)
            self.assertEqual([os.path.basename(p) for p in f.files],
                             ["font-0032-AAAAAA+Times.ttf", "font-0033-AAAAAB+Times.ttf", "font-0050-GHIJKL+Arial_Bold.ttf"])
            self.assertEqual((f.find("AAAAAA+Times"), f.find("AAAAAB+Times")), ([7], [8]))
            self.assertEqual(f.ids()[9], os.path.join(d, "font-0050-GHIJKL+Arial_Bold.ttf"))
            self.assertEqual(f.find("GHIJKL+Arial,Bold"), [9], "as textpos writes the name")
            self.assertEqual((f.find("Times"), f.find("Arial")), ([], []), "another subset, and two of one name")
            self.assertEqual(judge.Fonts("", d, 0, extract=False).files, [], "the setter's lists stay as they were")


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS + ("xelatex",)), "needs " + ", ".join(TOOLS + ("xelatex",)))
class JudgeTrueTypeCloselySet(JudgeSetterTrueType):
    """closely set TrueType text: a neighbour reaches into a letter's window, and where the letters were cut out of the
    two rendered pages its ink made a right letter wrong (held-out lib:a66626da9d06 p197: 274 of 299 letters counted
    wrong in our column were right). From the programs' outlines each letter is compared alone; a wrong letter and a
    lost accent stay findings, one each (coordinator, 2026-12-14)"""
    BODY = ["Une élève célèbre a cédé le reste de sa récente thèse.", "Elle a été rédigée entre deux siècles."]
    HEAD = "Une thèse"
    MORE = "\\addfontfeature{LetterSpace=-6.0}"

    def glyphs(self, res):
        return res["glyph"] + res["a_unpaired"] + res["b_unpaired"]

    def test_a_wrong_letter_is_a_glyph_finding(self):
        res, out = self.run_judge("wrong", [self.HEAD, self.BODY[0].replace("reste", "rcste"), self.BODY[1]])
        self.assertEqual(self.glyphs(res), 1, [ln for ln in out.splitlines() if ln.startswith("G ") and ln.split()[8] == "1"])

    def test_a_lost_accent_is_a_glyph_finding(self):
        res, out = self.run_judge("accent", [self.HEAD, self.BODY[0], self.BODY[1].replace("rédigée", "redigée")])
        self.assertEqual(self.glyphs(res), 1, [ln for ln in out.splitlines() if ln.startswith("G ") and ln.split()[8] == "1"])

    def test_the_outlines_are_read(self):
        res, _ = self.run_judge("outlines", [self.HEAD] + self.BODY)
        self.assertEqual(res.get("a_page_ink", 0), 0)

    def test_without_outlines_the_rendered_ink_is_compared(self):
        """the way back: a program whose outlines are not read (INKCMP says so glyph by glyph) costs no letter"""
        real = judge.glyph_job

        def failing(fonts, pairs, *more):
            r, names = real(fonts, pairs, *more)
            tt = {i for f in fonts for i in getattr(f, "tt", {}).values()}
            uses = lambda s: isinstance(s, tuple) and not isinstance(s[0], str) and tt & set(s[0])
            return ["A no" if uses(p[0]) else "B no" if uses(p[1]) else v for p, v in zip(pairs, r)], names
        judge.glyph_job = failing
        try:
            res, _ = self.run_judge("ink", [self.HEAD, self.BODY[0].replace("reste", "rcste"), self.BODY[1]])
        finally:
            judge.glyph_job = real
        self.assertEqual(res.get("no_outline", 0), 0)
        self.assertGreater(res["a_page_ink"], 60)
        self.assertEqual(self.glyphs(res), 2, "the wrong letter, and the one beside it, as before the outlines")


@unittest.skipUnless(subprocess.run(["kpsewhich", "CharisSIL-Regular.ttf"], capture_output=True).stdout.strip()
                     if shutil.which("kpsewhich") else False, "needs CharisSIL of TeX Live")
class JudgeTrueTypeLigature(JudgeSetterTrueType):
    """the page draws fi as one glyph that has only a number, the reading's f and i are set apart from the same program:
    the ligature is compared with both, not with the f alone (held-out lib:a5bfafbb1e44 p8, CharisSIL: 19 right letters
    flagged at solid 85)"""
    BODY = ["Der Elefant findet Pflanzen und Fische.", "Auch im Winter findet er den Fluss."]
    HEAD = "Die Tiere"
    MORE = "\\fontspec[Ligatures=Common]{CharisSIL-Regular.ttf}"

    def found(self, name, *texts):
        res, out = self.run_judge(name, [self.HEAD] + list(texts))
        self.assertIn("set by setter", out)
        return [ln for ln in out.splitlines() if ln.startswith("G ") and ln.split()[8] == "1"], \
            res["a_unpaired"] + res["b_unpaired"]

    def test_set_apart_it_is_right(self):
        self.assertTrue(setter.id_ligatures(judge.trace_text(self.pdf, 1, 1)), "the page draws ligatures by number")
        apart = [t.replace("fi", "f{}i").replace("fl", "f{}l") for t in self.BODY]
        self.assertEqual(self.found("apart", *apart), ([], 0))

    def test_a_wrong_letter_is_a_glyph_finding(self):
        for name, text in (("second", "f{}lndet"), ("first", "tindet"), ("one", "fmdet")):
            g, u = self.found(name, self.BODY[0].replace("fl", "f{}l"), self.BODY[1].replace("findet", text))
            self.assertGreaterEqual(len(g) + u, 1, name)


class JudgeOwnProgram(unittest.TestCase):
    """the judge runs only the program built from its own tree's C sources (2026-12-14: a copied build/ held a program of
    12-01, and two commits' gates ran with it)"""

    def with_program(self, text):
        real = judge.INKCMP
        self.addCleanup(setattr, judge, "INKCMP", real)
        d = tempfile.mkdtemp(prefix="test-judge-program-")
        self.addCleanup(shutil.rmtree, d)
        judge.INKCMP = os.path.join(d, "inkcmp")
        if text is not None:
            with open(judge.INKCMP, "w") as fh:
                fh.write("#!/bin/sh\n" + text)
            os.chmod(judge.INKCMP, 0o755)

    def test_the_trees_own_program_is_taken(self):
        judge.own_program()
        self.with_program("echo " + judge._PROGRAM_OF[judge.INKCMP][1])
        judge.own_program()

    def test_another_is_refused_before_any_page(self):
        for text in ("echo 0123456789abcdef", "echo usage >&2; exit 2", None):      # other sources, an old one, none
            self.with_program(text)
            with self.assertRaises(judge.OldProgram):
                judge.glyph_job([], [], None)
            with self.assertRaises(judge.OldProgram):
                judge.own_program()
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(judge.main(["none.pdf", "1", "none.json"]), 4)
            self.assertIn("run make", err.getvalue())


class JudgeCommandRoute(unittest.TestCase):
    """the command's route without --route is glyph, the board's (pdfdrill-51's re-judges took render by default and
    measured another instrument); a named route is kept, an unknown one refused"""

    def routes(self, argv):
        got, real = [], (judge.judge, judge.judge_batch)
        judge.judge = lambda *a, **k: got.append(k["route"])
        judge.judge_batch = lambda jobs, **k: (got.append(k["route"]), {})[1]
        try:
            with tempfile.TemporaryDirectory(prefix="test-judge-cli-") as d:
                jobs = os.path.join(d, "jobs.tsv")
                with open(jobs, "w") as fh:
                    fh.write("a.pdf\t1\tr.lines.json\t%s\n" % d)
                code = judge.main([x.replace("JOBS", jobs).replace("WD", d) for x in argv])
        finally:
            judge.judge, judge.judge_batch = real
        return code, got

    def test_the_default_is_the_boards_route(self):
        self.assertEqual(self.routes(["a.pdf", "2", "r.lines.json", "--work", "WD"]), (0, ["glyph"]))
        self.assertEqual(self.routes(["--batch", "JOBS", "--work", "WD"]), (0, ["glyph"]))

    def test_a_named_route_is_kept(self):
        self.assertEqual(self.routes(["a.pdf", "2", "r.lines.json", "--work", "WD", "--route", "render"]), (0, ["render"]))
        self.assertEqual(self.routes(["a.pdf", "2", "r.lines.json", "--work", "WD", "--route", "scan"]), (0, ["scan"]))
        self.assertEqual(self.routes(["a.pdf", "2", "r.lines.json", "--work", "WD", "--route", "glif"])[0], 2)


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS + ("fontforge", "afm2tfm")), "needs fontforge, afm2tfm")
class JudgeOwnFonts(unittest.TestCase):
    """the page's own text programs as pdflatex text faces (inkdrill/ownfont.py): on held-out lib:840d3e7b6fef p242
    (newpx's Pagella, newtx's typewriter t1xtt) a right reading's typewriter lines, written as plain text, were set in
    the body face and flagged in every column; a reading that asks for another face still meets another design
    (coordinator, 2026-12-01)"""
    BODY = "Die Annahme gilt, und wir finden Effizienz und Wurzel."
    CODE = "return value of the function is true"

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-own-")
        d = cls.tmp.name
        with open(os.path.join(d, "page.tex"), "w") as fh:
            fh.write("\\documentclass[10pt]{article}\\usepackage[T1]{fontenc}\\usepackage{newpxtext}\\usepackage{newtxtt}"
                     "\\pagestyle{empty}\\begin{document}\\noindent " + cls.BODY + "\\par\\noindent " + cls.BODY
                     + "\\par\\noindent\\texttt{" + cls.CODE + "}\\end{document}\n")
        subprocess.run(["pdflatex", "-interaction=nonstopmode", "page.tex"], cwd=d, capture_output=True, check=True)
        cls.pdf = os.path.join(d, "page.pdf")
        x = subprocess.run(["pdftotext", "-bbox-layout", cls.pdf, "-"], capture_output=True, text=True, check=True).stdout
        cls.boxes = [tuple(float(v) for v in m) for m in LINE_BOX.findall(x)]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_judge(self, name, texts, own=True):
        keep = ownfont.available
        if not own:
            ownfont.available = lambda: False
        try:
            d = os.path.join(self.tmp.name, name)
            os.makedirs(d)
            wpt, hpt = judge.page_size(self.pdf, 1)
            k = 200 / 72
            lines = [{"type": "text", "text": t, "region": {"top_left_x": int(b[0] * k) - 2,
                                                            "top_left_y": int(b[1] * k) - 2,
                                                            "width": int((b[2] - b[0]) * k) + 4,
                                                            "height": int((b[3] - b[1]) * k) + 4}}
                     for t, b in zip(texts, self.boxes)]
            lj = os.path.join(d, "r.lines.json")
            with open(lj, "w") as fh:
                json.dump({"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k),
                                      "lines": lines}]}, fh)
            out = io.StringIO()
            res = judge.judge(self.pdf, 1, lj, os.path.join(d, "w"), out=out, route="glyph", setter=False)
            return res, out.getvalue()
        finally:
            ownfont.available = keep

    def test_the_fixture(self):
        self.assertEqual(len(self.boxes), 3)
        self.assertEqual(judge.font_preamble(self.pdf, 1)[0], "palatino")

    def test_a_right_reading_pairs_with_the_pages_own_faces(self):
        res, out = self.run_judge("own", [self.BODY, self.BODY, self.CODE])
        self.assertIn("\\pdfmapline{+O", open(os.path.join(self.tmp.name, "own", "w", "lines.tex")).read())
        before, _ = self.run_judge("standin", [self.BODY, self.BODY, self.CODE], own=False)
        self.assertGreaterEqual(before["glyph"], 10, "the typewriter line set in the stand-in body face")
        self.assertLessEqual(res["glyph"], 4, [l for l in out.splitlines() if l.startswith("G ") and l.split()[8] == "1"])
        self.assertEqual((res["a_unpaired"], res["b_unpaired"]), (0, 0), "fi, ffi set as the page sets them")
        # the header and JUDGE1 say the route acted, and say it only where it did (state 151 could not tell)
        self.assertGreaterEqual(res["own_faces"], 2, "a body face and a typewriter face of the page's own")
        self.assertRegex(re.search(r"^# page .*$", out, re.M)[0], r", own: \S")
        self.assertEqual(before["own_faces"], 0)

    def test_another_kind_of_face_is_still_charged(self):
        right, _ = self.run_judge("plain", [self.BODY, self.BODY, self.CODE])
        res, _ = self.run_judge("sf", ["\\textsf{" + self.BODY + "}", self.BODY, self.CODE])
        self.assertGreater(res["glyph"] + res["style"], right["glyph"] + right["style"] + 20)

    @unittest.skipUnless(shutil.which("fontforge"), "fontforge")
    def test_tabular_figures_stand_for_the_digits_a_subset_lacks(self):
        # held-out fncom-16-1078150 p3: a CFF subset of MuseoSans-500 holds zero.tnum ... only, no character map
        with tempfile.TemporaryDirectory(prefix="test-judge-tnum-") as d:
            src = os.path.join(d, "src.sfd")
            subprocess.run(["fontforge", "-quiet", "-lang=py", "-c",
                            "import fontforge, sys\nf = fontforge.font()\n"
                            "for n in ('zero.tnum', 'one.tnum', 'two', 'two.tnum', 'a.sc'):\n"
                            "    g = f.createChar(-1, n); p = g.glyphPen(); p.moveTo((0, 0)); p.lineTo((100, 0)); "
                            "p.lineTo((100, 100)); p.closePath(); g.width = 500\n"
                            "f.save(sys.argv[1])\n", src], capture_output=True, check=True)
            out = os.path.join(d, "x.pfb")
            subprocess.run(["fontforge", "-quiet", "-lang=py", "-c", ownfont.FONTFORGE, src, out, "X", "", ""],
                           capture_output=True, check=True)
            with open(os.path.join(d, "x.afm"), encoding="latin-1") as fh:
                names = set(re.findall(r"^C\b.*?\bN (\S+) ;", fh.read(), re.M))
        self.assertLessEqual({"zero", "one", "two", "two.tnum", "a.sc"}, names, "a base it has stays its own; a.sc stays")
        self.assertNotIn("zero.tnum", names)

    def test_f_ligatures_are_written_where_the_program_has_them(self):
        # a PDF's program has no ligature table: pdflatex set f and i apart where the page prints fi (board
        # lib:3fe71b4ef018 p328, ours 0 -> .0124 at 344c93a)
        with tempfile.TemporaryDirectory(prefix="test-judge-afm-") as d:
            afm = os.path.join(d, "x.afm")
            with open(afm, "w") as fh:
                fh.write("StartCharMetrics 4\nC 102 ; WX 300 ; N f ; B 0 0 1 1 ;\nC 105 ; WX 250 ; N i ; B 0 0 1 1 ;\n"
                         "C 108 ; WX 250 ; N l ; B 0 0 1 1 ;\nC -1 ; WX 550 ; N fi ; B 0 0 1 1 ;\nEndCharMetrics\n")
            ownfont.ligatures(afm)
            text = open(afm).read()
        self.assertIn("N f ; B 0 0 1 1 ; L i fi ;", text)
        self.assertNotIn("L l fl", text, "no fl glyph, no fl ligature")

    def test_a_program_without_a_space_gets_one(self):
        # a TeX PDF embeds no space glyph: afm2tfm took the subset's glyph at code 32 (ffi, 0.827 em) or half an em for
        # the word space (held-out lib:8ca48a6a4709 p130: each word of a display's \\text a finding)
        head = "StartFontMetrics 2.0\nStartCharMetrics 2\n"
        two = "C 32 ; WX 827 ; N ffi ; B 0 0 1 1 ;\nC 97 ; WX 600 ; N a ; B 0 0 1 1 ;\n"
        tail = "EndCharMetrics\nEndFontMetrics\n"
        with tempfile.TemporaryDirectory(prefix="test-judge-space-") as d:
            afm, src, tfm = (os.path.join(d, n) for n in ("x.afm", "src.afm", "x.tfm"))
            with open(src, "w") as fh:
                fh.write(head + "C 32 ; WX 333 ; N space ; B 0 0 0 0 ;\nC 97 ; WX 444 ; N a ; B 0 0 1 1 ;\n" + tail)
            for body, kw, want in ((two, {}, 250), (two, {"name": "ABCDEF+FormataOTF-Reg"}, 278),
                                   (two, {"name": "ABCDEF+TeX_CM_Roman"}, 333), (two, {"source": src}, 333),
                                   (two.replace("827", "600"), {"mono": True}, 600),
                                   (two + "C -1 ; WX 0 ; N space ; B 0 0 0 0 ;\n", {}, 250),
                                   (two + "C -1 ; WX 310 ; N space ; B 0 0 0 0 ;\n", {"source": src}, 310)):
                with self.subTest(kw=kw, want=want):
                    with open(afm, "w") as fh:
                        fh.write(head + body + tail)
                    ownfont.space(afm, **kw)
                    with open(afm) as fh:
                        text = fh.read()
                    self.assertEqual(re.findall(r"WX (\S+) ; N space ;", text), [str(want)])
                    said = ownfont.guessed('\\pdfmapline{+x x " E " <ec.enc <%s.pfb}' % afm[:-4])
                    self.assertEqual(len(said), int("source" not in kw), "a guess is said, and only a guess")
                    if "Formata" in kw.get("name", ""):
                        self.assertEqual(said, ["word space of FormataOTF-Reg guessed: 0.278 em, as Helvetica's"])
                    subprocess.run(["afm2tfm", afm, "-T", ownfont.enc()[0], tfm], capture_output=True, cwd=d)
                    pl = subprocess.run(["tftopl", tfm], capture_output=True, text=True).stdout
                    self.assertAlmostEqual(float(re.search(r"\(SPACE R (\S+)\)", pl)[1]), want / 1000, places=4)

    def test_kerning_and_ligatures_reach_the_tfm(self):
        # afm2tfm writes neither into a raw TFM: without kerning a kerned neighbour stood elsewhere in a glyph's
        # window (heldout2 dmoi4 p471: Yo, three Y flagged; MathPix .0365 -> .0144 with it)
        src = subprocess.run(["kpsewhich", "zplr.pfb"], capture_output=True, text=True).stdout.strip()
        afm = ownfont.tex_afm("TeXGyrePagellaX-Regular")
        if not (src and afm):
            self.skipTest("needs newpx's zplr.pfb and TeXGyrePagellaX-Regular.afm")
        with tempfile.TemporaryDirectory(prefix="test-judge-kern-") as d:
            tag = ownfont.make(src, "", False, d, afm)
            pl = subprocess.run(["tftopl", ownfont.TFM[tag]], capture_output=True, text=True).stdout
        self.assertGreater(pl.count("(KRN "), 100)
        self.assertIn("(LIG C i O 34)", pl)

    def test_tex_gyre_is_kerned_by_its_q_afm(self):
        # the TeX tree names TeX Gyre Termes' AFM qtmr.afm: found by the page font's name, the own Termes is kerned
        afm = ownfont.tex_afm("ABCDEF+TeXGyreTermes-Regular")
        if not afm:
            self.skipTest("needs tex-gyre's qtmr.afm")
        self.assertTrue(afm.endswith("qtmr.afm"))
        self.assertTrue(ownfont.tex_afm("TeXGyreTermes-BoldItalic").endswith("qtmbi.afm"))
        self.assertIsNone(ownfont.tex_afm("TeXGyreTermesQ-Regular"), "no such face: no q file guessed")
        # Linotype's Times LT Std: kerned by Adobe's Times metrics (lib:7fb3308a542d p15)
        self.assertTrue(ownfont.tex_afm("ABCDEF+TimesLTStd-Italic").endswith("ptmri8a.afm"))

    def test_a_relative_cache_folder_works(self):
        # board_run's batch gives every work folder relative to its own (work/heldout151/...): afm2tfm, run in the
        # cache folder, found no AFM there, no face was made, and state 151 set lib:840d3e7b6fef p242 and eiii_2011
        # p38 in the stand-ins again (.2160 and .1093 against .0599 and .0121)
        src = subprocess.run(["kpsewhich", "zplr.pfb"], capture_output=True, text=True).stdout.strip()
        if not src:
            self.skipTest("needs newpx's zplr.pfb")
        here = os.getcwd()
        with tempfile.TemporaryDirectory(prefix="test-judge-relcache-") as d:
            os.chdir(d)
            try:
                tag = ownfont.make(src, "", False, os.path.join("work", "own"))
            finally:
                os.chdir(here)
            self.assertIsNotNone(tag)
            self.assertTrue(os.path.isabs(ownfont.TFM[tag]))
            self.assertTrue(os.path.exists(ownfont.TFM[tag]))

    def test_a_built_face_is_shared_by_its_full_key(self):
        # pages share the faces they build (ownfont.shared): a second page takes the folder without fontforge, a face
        # made from other inputs (another AFM's kerning, another name) gets its own folder under the same short tag,
        # and a build that fails leaves neither a folder nor a part of one
        src = subprocess.run(["kpsewhich", "zplr.pfb"], capture_output=True, text=True).stdout.strip()
        afm = ownfont.tex_afm("TeXGyrePagellaX-Regular")
        if not (src and afm):
            self.skipTest("needs newpx's zplr.pfb and TeXGyrePagellaX-Regular.afm")
        with tempfile.TemporaryDirectory(prefix="test-judge-shared-") as d:
            self.addCleanup(setattr, ownfont, "PAGE", ownfont.PAGE)
            ownfont.PAGE = os.path.join(d, "page-1")
            first = ownfont.make(src, "", False, d, afm)
            tfm = ownfont.TFM.pop(first)
            tool = ownfont.tool
            calls, real = [], tool.run
            tool.run = lambda args, *a, **k: calls.append(args[0]) or real(args, *a, **k)
            try:
                self.assertEqual((ownfont.make(src, "", False, d), ownfont.TFM[first], calls), (first, tfm, []),
                                 "on one page the first face of a tag stands, other options or not")
                ownfont.PAGE = os.path.join(d, "page-2")
                again = ownfont.make(src, "", False, d, afm)
                self.assertEqual((again, ownfont.TFM[again], calls), (first, tfm, []), "another page: no tool")
                ownfont.PAGE = os.path.join(d, "page-3")
                plain = ownfont.make(src, "", False, d)
                self.assertIn("fontforge", calls, "no kerning AFM: built again")
                ownfont.PAGE = os.path.join(d, "page-4")
                named = ownfont.make(src, "", False, d, None, name="InkOther")
            finally:
                tool.run = real
            self.assertEqual({first, plain, named}, {first}, "the tag is the font's name: the same short tag")
            self.assertEqual(len({tfm, ownfont.TFM[plain]}), 2, "but another folder")
            self.assertEqual(len([f for f in os.listdir(d) if not f.startswith("S")]), 3)
            bad = os.path.join(d, "bad.pfb")
            with open(bad, "w") as fh:
                fh.write("not a font")
            self.assertIsNone(ownfont.make(bad, "", False, d))
            self.assertEqual(len(os.listdir(d)), 4, "no folder and no part folder left by the failed build")
            tool.run = lambda args, *a, **k: (subprocess.CompletedProcess(args, 0, "", "") if args[0] == "fontforge"
                                              else real(args, *a, **k))
            try:                                     # fontforge made nothing: the other way a build fails
                self.assertIsNone(ownfont.make(src, "b", False, d))
            finally:
                tool.run = real
            self.assertEqual(len(os.listdir(d)), 4, "nor by one that fontforge made nothing of")

    def test_a_tex_font_behind_an_obfuscation_prefix_keeps_its_setting(self):
        # "KhnwyxTimes-Roman" is URW Times, which pdflatex loads itself (board lib:3fe71b4ef018 p328)
        pre, fams = ownfont.preamble(collections.Counter({"SQJWRA+KhnwyxTimes-Roman": 100}), lambda n: "/x.pfa",
                                     judge.style, judge.MATHFONT, False, "ptm", self.tmp.name)
        self.assertEqual((pre, fams), ("", {}))

    def test_a_face_the_page_has_not_is_still_a_style_finding(self):
        res, _ = self.run_judge("bf", ["\\textbf{" + self.BODY + "}", self.BODY, self.CODE])
        self.assertGreater(res["style"], 20)


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class JudgeCandidatePairs(unittest.TestCase):
    """a wildcard's CM candidates are read for their shape only: sent as `cand`, the C job counts no holes for them
    (held-out lib:2e7715ad935a p202: 41845 candidates, the job 57.6 -> about 11 s); every other number is the pair's"""

    def test_a_candidate_is_the_pair_without_its_holes(self):
        fc = judge.CandidateFonts(0)
        f = fc.by["cmr10"]
        m = (40.0, 0.0, 0.0, -40.0)
        pairs = [(([f], "plus", m, 30.0, 60.0), ([f], "equal", m, 30.0, 60.0), (20, 20, 80, 80), []),
                 (([f], "plus", m, 30.0, 60.0), ([f], "plus", m, 30.0, 60.0), (20, 20, 80, 80), [])]
        full, _ = judge.glyph_job([fc], pairs, None)
        shape, _ = judge.glyph_job([fc], pairs, None, shape_only={0})
        self.assertEqual(shape[1], full[1], "a pair not marked is untouched")
        self.assertEqual((shape[0][3], shape[0][4]), (-1, -1))
        self.assertEqual(shape[0][:3] + shape[0][5:], full[0][:3] + full[0][5:])
        self.assertGreater(full[0][5], 0, "plus and equal differ in shape")


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class JudgeFullFontNames(unittest.TestCase):
    """mutool cuts a font name at 31 characters (trace, subset tag kept) and drops the tag after the cut (stext): an
    obfuscation prefix of 24 letters left nothing of the family to read (held-out lib:a38c1f512260 p149,
    FONT_UNMAPPED). The name comes back from the PDF's own BaseFonts where the cut names exactly one"""
    PREFIX = "QwrtzpXbcdfgHjklmnVbnmkl"            # 24 letters, as lib:a38c1f512260's

    def page(self, d, renames, bold=False):
        with open(os.path.join(d, "p.tex"), "w") as fh:
            fh.write("\\documentclass{article}\\usepackage{times}\\pagestyle{empty}\\begin{document}"
                     "Die Annahme liefert eine positive Wurzel, und die rechte Seite bleibt gleich."
                     + (" \\textbf{Fett gesetzt und noch mehr fett.}" if bold else "") + "\\end{document}\n")
        subprocess.run(["pdflatex", "-interaction=nonstopmode", "p.tex"], cwd=d, capture_output=True, check=True)
        subprocess.run(["mutool", "clean", "-d", "p.pdf", "u.pdf"], cwd=d, capture_output=True, check=True)
        with open(os.path.join(d, "u.pdf"), "rb") as fh:
            raw = fh.read()
        for old, new in renames:
            raw = raw.replace(old.encode(), new.encode())
        with open(os.path.join(d, "v.pdf"), "wb") as fh:
            fh.write(raw)
        subprocess.run(["mutool", "clean", "v.pdf", "w.pdf"], cwd=d, capture_output=True, check=True)
        return os.path.join(d, "w.pdf")

    def test_a_cut_name_is_read_in_full(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-cut-") as d:
            pdf = self.page(d, [("NimbusRomNo9L-Regu", self.PREFIX + "Times-Roman")])
            st = set(re.findall(r'<font name="([^"]*)"', judge.stext(pdf, "1")))
            self.assertIn(self.PREFIX + "Times-Roman", st)
            self.assertNotIn(self.PREFIX, st)
            self.assertIn(self.PREFIX + "Times-Roman", judge.trace_text(pdf, 1, 1))
            self.assertEqual(judge.font_preamble(pdf, 1)[0], "times")

    def test_a_cut_two_fonts_share_stays_as_it_is(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-cut2-") as d:
            pdf = self.page(d, [("NimbusRomNo9L-Regu", self.PREFIX + "Times-Roman"),
                                ("NimbusRomNo9L-Medi", self.PREFIX + "Times-Bold")], bold=True)
            self.assertIn(self.PREFIX, set(re.findall(r'<font name="([^"]*)"', judge.stext(pdf, "1"))))
            full = judge.full_names(pdf, 1, 1)
            self.assertNotIn(self.PREFIX, full, "stext's untagged cut names two fonts: neither is guessed")
            self.assertEqual(len(full), 2, "trace keeps the subset tags: each tagged cut names one font")


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class JudgeCMBright(unittest.TestCase):
    """CM Bright (\\usepackage{cmbright}) is a TeX family: held-out lib:4fe66a01e509 p335 was FONT_UNMAPPED, and its
    oblique SFBMO read upright, so a plain reading against it was glyph findings rather than style findings"""

    def test_faces_by_suffix(self):
        self.assertEqual([judge.style(n) for n in ("SFBMR10", "SFBMO10", "SFBMB10", "HFBR8", "HFBRSL10", "HFBRBX10",
                                                   "HFBRMI9", "HFBRSY10")],
                         ["", "i", "b", "", "i", "b", "xi", "x"])
        self.assertTrue(re.search(judge.MATHFONT, "HFBRMI10") and re.search(judge.MATHFONT, "HFBRSY8"))
        self.assertFalse(re.search(judge.MATHFONT, "HFBR10") or re.search(judge.MATHFONT, "SFBMR10"))
        self.assertTrue(ownfont.TEX_LOADED.match("SFBMR10") and ownfont.TEX_LOADED.match("HFBR10"))

    def test_a_cmbright_page_is_its_family(self):
        if not subprocess.run(["kpsewhich", "cmbright.sty"], capture_output=True, text=True).stdout.strip():
            self.skipTest("needs cmbright")
        with tempfile.TemporaryDirectory(prefix="test-judge-cmbr-") as d:
            with open(os.path.join(d, "p.tex"), "w") as fh:
                fh.write("\\documentclass{article}\\usepackage[T1]{fontenc}\\usepackage{cmbright}\\pagestyle{empty}"
                         "\\begin{document}Die Annahme liefert eine positive Wurzel, und die rechte Seite bleibt gleich: "
                         "$x_1 + \\alpha \\leq y$. \\textsl{Schr\\\"ag gesetzt.}\\end{document}\n")
            subprocess.run(["pdflatex", "-interaction=nonstopmode", "p.tex"], cwd=d, capture_output=True, check=True)
            pdf = os.path.join(d, "p.pdf")
            fam, pre = judge.font_preamble(pdf, 1)[:2]
            self.assertEqual(fam, "cmbright")
            self.assertIn("cmbright", pre)
            names = set(re.findall(r'<font name="([^"]*)"', judge.stext(pdf, "1")))
            self.assertIn("i", {judge.style(n) for n in names if n.startswith("SFBMO")}, names)


class JudgeCMFaceNames(unittest.TestCase):
    """CM's slanted faces and cm-super's/EC's two-letter shape codes name a face: CMSL10, SFSL1000, SFBX1000 and
    SFCC1000 read plain before, so a page's bold or slanted glyph met a reading's \\textbf or \\textsl as a shape"""

    def test_every_face_class_fires(self):
        want = {"CMSL10": "i", "CMBXSL10": "bi", "CMSSI10": "i", "CMSSBXO10": "bi", "CMSLTT10": "mi", "CMSS10": "",
                "CMR10": "", "SFRM1000": "", "SFSL1000": "i", "SFBX1000": "b", "SFBL1000": "bi", "SFCC1000": "c",
                "SFXC1000": "bc", "SFTT1000": "m", "SFIT1000": "mi", "SFSS1000": "", "SFSO1000": "bi",
                "ECBX1000": "b", "ECSL1200": "i", "TCRM1000": ""}
        self.assertEqual({n: judge.style(n) for n in want}, want)

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_ot1_sans_and_small_caps_are_set_in_ot1(self):
        # their faces now read, cm-super's SFSX and SFCC against the page's CMSSBX and CMCSC were glyph findings
        with tempfile.TemporaryDirectory(prefix="test-judge-ot1sf-") as d:
            with open(os.path.join(d, "p.tex"), "w") as fh:
                fh.write("\\documentclass{article}\\pagestyle{empty}\\begin{document}Die Annahme liefert eine Wurzel. "
                         "\\textsf{\\textbf{Spezifische W\\\"arme}} und \\textsc{Kapit\\\"alchen}.\\end{document}\n")
            subprocess.run(["pdflatex", "-interaction=nonstopmode", "p.tex"], cwd=d, capture_output=True, check=True)
            pre = judge.font_preamble(os.path.join(d, "p.pdf"), 1)[1]
        self.assertIn(judge.OT1_SF, pre)
        self.assertIn(judge.OT1_SC, pre)

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_a_typewriter_underscore_is_cmtts_glyph(self):
        # held-out ldow2014_paper_03 p6 prints CMTT9's underscore glyph; OT1's drawn rule left all 6 unpaired.
        # In a text face \_ stays the rule
        with tempfile.TemporaryDirectory(prefix="test-judge-us-") as d:
            with open(os.path.join(d, "p.tex"), "w") as fh:
                fh.write("\\documentclass{article}\\usepackage[T1]{fontenc}" + judge.OT1_TT + "\\pagestyle{empty}"
                         "\\begin{document}\\texttt{Barack\\_Obama} und Roman\\_Text\\end{document}\n")
            subprocess.run(["pdflatex", "-interaction=nonstopmode", "p.tex"], cwd=d, capture_output=True, check=True)
            tr = subprocess.run(["mutool", "trace", os.path.join(d, "p.pdf"), "1"], capture_output=True, text=True).stdout
        tt = [sp for sp in re.split(r"<span ", tr) if re.search(r'font="[A-Z]{6}\+CMTT', sp)]
        self.assertTrue(tt and any('unicode="_"' in sp for sp in tt), "cmtt's own underscore glyph")
        self.assertNotIn("<fill_path", tr, "no drawn rule: T1's text \\_ is its glyph, the typewriter's cmtt's")

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_an_ot1_pages_text_underscore_is_a_rule(self):
        # OT1 draws \_ in text as a rule; the judge's T1 set a glyph (held-out ldow2014_paper_03 p6)
        with tempfile.TemporaryDirectory(prefix="test-judge-us1-") as d:
            with open(os.path.join(d, "p.tex"), "w") as fh:
                fh.write("\\documentclass{article}\\pagestyle{empty}\\begin{document}Die Annahme liefert eine Wurzel "
                         "\\textit{co\\_count} und Wort\\_Wort.\\end{document}\n")
            subprocess.run(["pdflatex", "-interaction=nonstopmode", "p.tex"], cwd=d, capture_output=True, check=True)
            pre = judge.font_preamble(os.path.join(d, "p.pdf"), 1)[1]
            self.assertIn(judge.OT1_UNDERSCORE, pre)
            with open(os.path.join(d, "q.tex"), "w") as fh:
                fh.write("\\documentclass{article}\\usepackage[T1]{fontenc}" + judge.OT1_UNDERSCORE + "\\pagestyle{empty}"
                         "\\begin{document}\\textit{co\\_count} \\texttt{a\\_b}\\end{document}\n")
            subprocess.run(["pdflatex", "-interaction=nonstopmode", "q.tex"], cwd=d, capture_output=True, check=True)
            tr = subprocess.run(["mutool", "trace", os.path.join(d, "q.pdf"), "1"], capture_output=True, text=True).stdout
        self.assertEqual(tr.count('unicode="_"'), 1, "the typewriter keeps its glyph, the italic draws none")
        self.assertRegex(tr, r"<(?:fill|stroke)_path", "the italic's \\_ is a rule (pdfTeX strokes it)")

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_bold_inside_typewriter_is_bold(self):
        # board lib:d68e0271bd4d p334: cmtt has no bold, LaTeX set cmtt/m for \textbf in \texttt, and a reading's
        # wrong bold drew the page's medium ink exactly
        for tt in ("", judge.OT1_TT):
            with tempfile.TemporaryDirectory(prefix="test-judge-bftt-") as d:
                with open(os.path.join(d, "p.tex"), "w") as fh:
                    fh.write("\\documentclass{article}\\usepackage[T1]{fontenc}" + judge.BOLD_TT + tt +
                             "\\pagestyle{empty}\\begin{document}\\texttt{sol \\textbf{solution}}\\end{document}\n")
                subprocess.run(["pdflatex", "-interaction=nonstopmode", "p.tex"], cwd=d, capture_output=True, check=True)
                tr = subprocess.run(["mutool", "trace", os.path.join(d, "p.pdf"), "1"], capture_output=True,
                                    text=True).stdout
                log = open(os.path.join(d, "p.log"), errors="replace").read()
            fonts = set(re.findall(r'font="[A-Z]{6}\+([^"]+)"', tr))
            self.assertTrue(any(re.fullmatch(r"(?:t1)?xbtt|TXBTT", f, re.I) for f in fonts), (tt or "T1", fonts))
            self.assertEqual(len(fonts), 2, "the medium typewriter beside it")
            self.assertNotIn("not available", log)

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_a_wrong_bold_in_typewriter_is_seen(self):
        # the judge's own setting (BOLD_TT in lines.tex; the setter draws its bold apart): the planted reading of board
        # lib:d68e0271bd4d p334 ours L7, a page set by pdflatex
        page = "Die Annahme liefert eine Wurzel. \\texttt{(solution*|mc*)}"
        with tempfile.TemporaryDirectory(prefix="test-judge-bftt2-") as tmp:
            _, right = _accent_case(tmp, "right", page, "Die Annahme liefert eine Wurzel. \\texttt{(solution*|mc*)}", setter=False)
            _, bold = _accent_case(tmp, "bold", page,
                                   "Die Annahme liefert eine Wurzel. \\texttt{(\\textbf{solution}*|mc*)}", setter=False)
        found = lambda out: [ln for ln in out if ln.startswith("G ") and ln.split()[-1] in ("g", "s")]
        self.assertEqual(found(right), [], "the right reading: ink-exact")
        self.assertGreaterEqual(len(found(bold)), 4, "the bold solution against the page's medium")

    def test_maths_and_plain_cm_unchanged(self):
        self.assertEqual([judge.style(n) for n in ("CMMI10", "CMSY10", "CMTI10", "CMBX10", "CMTT10", "CMCSC10")],
                         ["xi", "x", "i", "b", "m", "c"])


class JudgeBaselineSkip(unittest.TestCase):
    """a line is set at LaTeX's own baselineskip for its size: matrices' rows and brackets are as tall as it makes
    them (held-out Uebung_02 p1, 13.6 pt at 10.95, where 1.2 times gave 13.14)"""

    def test_latex_sizes(self):
        self.assertEqual([judge.latex_skip(x) for x in (10, 10.95, 9, 12, 8)], [12, 13.6, 11, 14.5, 9.5])
        self.assertEqual(judge.latex_skip(10.98), 13.6, "a size read to 0.03 pt is still LaTeX's 11 pt")

    def test_other_sizes_keep_one_point_two(self):
        self.assertAlmostEqual(judge.latex_skip(11.5), 13.8)
        self.assertAlmostEqual(judge.latex_skip(7.5), 9.0)


class LineSpreadUnit(unittest.TestCase):
    """the page's own line pitch as \\linespread, which an array's rows and so a \\left[ take (eqlists 2004.05631v1,
    tufte-book 10 on 14 pt: \\left[ one size step small on 34 brackets)"""

    @staticmethod
    def page(pitch, lines=8, size=9.9626, font="LinLibertineT", n=20):
        return [(ch, 72 + 5 * i, 100 + pitch * k, 0, 0, 0, 0, font, size)
                for k in range(lines) for i, ch in enumerate(("abcdefghij" * 3)[:n])]

    def test_a_14pt_pitch_at_10pt_is_its_linespread(self):
        got = judge.line_spread(self.page(14))
        self.assertEqual(got, "\\linespread{%.4f}" % (14 * 72.27 / 72 / 12))

    def test_latexs_own_pitch_is_none(self):
        self.assertEqual(judge.line_spread(self.page(12 * 72 / 72.27)), "")
        self.assertEqual(judge.line_spread(self.page(12.2 * 72 / 72.27)), "", "within SPREAD_MIN")

    def test_too_few_lines_say_nothing(self):
        self.assertEqual(judge.line_spread(self.page(14, lines=5)), "")
        self.assertNotEqual(judge.line_spread(self.page(14, lines=6)), "")

    def test_displays_and_maths_letters_do_not_vote(self):
        """short baselines (a display's, scripts) and maths italic are not text lines: 1407.4737 p12 read 1.45"""
        body = self.page(12 * 72 / 72.27)
        disp = [("x", 80 + 5 * i, 300 + 17 * k, 0, 0, 0, 0, "LinLibertineT", 9.9626) for k in range(12) for i in range(4)]
        self.assertEqual(judge.line_spread(body + disp), "")
        text = self.page(17, lines=12, n=judge.SPREAD_LINE)      # as many letters as a text line needs: it votes
        self.assertNotEqual(judge.line_spread(body + [(c, x, y + 400, *r) for c, x, y, *r in text]), "", "a text line")
        maths = self.page(17, lines=12, font="CMMI10")
        self.assertEqual(judge.line_spread(body + [(c, x, y + 400, *r) for c, x, y, *r in maths]), "")


class JudgeMathSizes(unittest.TestCase):
    """the page's maths sizes: a footnote's maths is not the script size, and scaled CMEX10 stays cmex10"""

    @staticmethod
    def glyph(ch, font, size):
        return (ch, 0, 0, 0, 0, 0, 0, font, size)

    def page(self, footnote_text):
        ac = [self.glyph("a", "CMR10", 9.963)] * 400 + [self.glyph("x", "CMMI10", 9.963)] * 60
        ac += [self.glyph("1", "CMR7", 6.974)] * 23 + self.scripted("n", "CMMI8", 7.97, 15, base=("x", "CMMI10", 9.963))
        return ac + [self.glyph("e", "CMR8", 7.97)] * footnote_text

    def test_a_footnotes_maths_is_not_the_script_size(self):
        # held-out 1411.5002 p52: 15 CMMI8 in a footnote of 357 CMR8 glyphs declared 8 pt scripts
        self.assertNotIn("{8}", judge.math_sizes(self.page(357)))

    def test_mathtimes_times_scripts_are_not_text(self):
        # MathTime sets its scripts in Times beside its maths (lib:55414ef637fe p63): counted as text letters, they
        # vetoed the vote and the page fell to mathptmx's 7.4 pt, 14 more glyph findings
        ac = [("a", 0, 0, 100 + 6 * i, 0, 105 + 6 * i, 10, "Times-Roman", 9.963) for i in range(400)]
        for i in range(30):
            x = 100 + 20 * i
            ac.append(("x", 0, 0, x, 500, x + 6, 510, "MTMI", 9.963))
            ac.append(("n", 0, 0, x + 6, 505, x + 10, 512, "Times-Italic", 6.974))
        self.assertIn("{7}", judge.math_sizes(ac))

    @staticmethod
    def scripted(ch, face, size, n, base=("s", "LinLibertineT", 8.966), x0=100, chain=None):
        """n base glyphs each with a digit as its subscript, just right of it and below its baseline; chain: a glyph
        of the digit's size between them (the minus of x^{-1})"""
        out = []
        for i in range(n):
            x, y = x0 + 30 * i, 100 + 20 * (i % 5)
            out.append((base[0], x, y, 0, 0, 0, 0, base[1], base[2]))
            if chain:
                out.append((chain, x + 4, y + 2, 0, 0, 0, 0, face, size))
                x += 3
            out.append((ch, x + 4, y + 2, 0, 0, 0, 0, face, size))
        return out

    def test_text_face_digits_vote_where_maths_letters_cannot(self):
        """eqlists 2001.04170 p4 (newtx-Libertine, 9 pt): s_1, s_2 in LinLibertineT at 7.27 bp and too few maths
        letters in scripts to vote; nothing was declared and 21 digits were flagged"""
        G, S = self.glyph, self.scripted
        base = [G("a", "LinLibertineT", 8.966)] * 400 + [G("x", "LibertineMathMI", 8.966)] * 60
        self.assertIn("{9.0000}{9.0000}{7.3}", judge.math_sizes(base + S("1", "LinLibertineT", 7.273, 30)))
        self.assertEqual(judge.math_sizes(base + S("1", "LinLibertineT", 7.273, 3)), "", "too few digits")
        # a word processor's superscripts, 0.6 of the text, count on a page set in its own programs only
        marks = base + S("1", "LinLibertineT", 5.38, 6)
        self.assertEqual(judge.math_sizes(marks), "")
        self.assertIn("{9.0000}{9.0000}{5.4}", judge.math_sizes(marks, judge.OWN_LEAST))
        self.assertEqual(judge.math_sizes(base + S("1", "LinLibertineT", 4.5, 6), judge.OWN_LEAST), "", "half: a mark's")
        # a table's digits share their neighbour's size and baseline: they are no scripts (held-out
        # lib:4035298a0439 p6, 70 Times digits at 9.33 bp declared 9.37 pt scripts), nor is a line's first glyph
        # below a larger line (lib:4333fb33b38b p51), or in another column a little off its baseline
        table = [("4", 100 + 5 * i, 300 + 12 * (i // 10), 0, 0, 0, 0, "LinLibertineT", 7.273) for i in range(200)]
        self.assertEqual(judge.math_sizes(base + table), "", "a table")
        below = [g for i in range(30) for g in (("a", 300, 100 + 20 * i, 0, 0, 0, 0, "LinLibertineT", 8.966),
                                                 ("4", 100, 112 + 20 * i, 0, 0, 0, 0, "LinLibertineT", 7.273))]
        self.assertEqual(judge.math_sizes(base + below), "", "the next line")
        apart = [g for i in range(30) for g in (("a", 100, 100 + 20 * i, 0, 0, 0, 0, "LinLibertineT", 8.966),
                                                 ("4", 300, 102 + 20 * i, 0, 0, 0, 0, "LinLibertineT", 7.273))]
        self.assertEqual(judge.math_sizes(base + apart), "", "another column")
        # where the maths letters vote, they decide: script digits at another size (1705.09391 p9) do not
        letters = base + S("n", "LibertineMathMI7", 7.273, 8, base=("x", "LibertineMathMI", 8.966), x0=2000)
        self.assertIn("{7.3}", judge.math_sizes(letters + S("4", "LinLibertineT", 6.48, 24)))
        # a size design sits at its own size (CMR7 at 7 under 7.3) and mathpazo's Palatino is scaled: neither votes
        for face, z in (("CMR7", 6.974), ("URWPalladioL-Roma", 7.57)):
            self.assertEqual(judge.math_sizes(base + S("1", face, z, 30)), "", face)
        # the scriptscript size, which few maths letters reach, the digits vote on too, through a script's run (the
        # 1 of x^{-1} after its minus: 1705.09391 p8, 3 letters at 4.5 against 5.48 bp digits), the script itself a
        # script (y^{n^{-1}}); straight off the body they are its scripts, as a footnote mark is (1306.1660 p3)
        nn = [g for i in range(10) for g in (("y", 100 + 30 * i, 100, 0, 0, 0, 0, "LibertineMathMI", 8.966),
                                              ("n", 105 + 30 * i, 97, 0, 0, 0, 0, "LibertineMathMI7", 7.273),
                                              ("-", 110 + 30 * i, 95, 0, 0, 0, 0, "LinLibertineT", 5.479),
                                              ("1", 113 + 30 * i, 95, 0, 0, 0, 0, "LinLibertineT", 5.479))]
        ss = letters + S("k", "LibertineMathMI5", 4.48, 3, base=("n", "LibertineMathMI7", 7.273), x0=4000)
        self.assertIn("{7.3}{5.5}", judge.math_sizes(ss + nn))
        self.assertIn("{7.3}{4.5}", judge.math_sizes(ss + S("1", "LinLibertineT", 5.479, 10,
                                                              base=("y", "LibertineMathMI", 8.966))))
        self.assertIn("{7.3}{4.5}", judge.math_sizes(ss + S("1", "LinLibertineT", 5.479, 10, chain="-",
                                                              base=("y", "LibertineMathMI", 8.966))), "a run keeps it")
        # on a classic TeX maths page an OpenType maths face's raised digits are a figure's (eqlists 2112.06360 p7:
        # TeXGyreBonumMath at 8.01 bp declared 8.05 pt scripts over the page's CMR7 at 6.97); with no classic maths
        # letters on the page (an OpenType maths page at its text size) they vote as any scalable face's
        cm = [G("a", "CMR10", 9.963)] * 1600 + [G("x", "CMMI10", 9.963)] * 150 + S("1", "CMR7", 6.974, 37,
                                                                                    base=("t", "CMMI10", 9.963))
        fig = S("2", "TeXGyreBonumMath-Regular", 8.01, 5, base=("x", "TeXGyreBonumMath-Regular", 12.33), x0=900)
        self.assertEqual(judge.math_sizes(cm + fig), "", "a figure's OpenType digits")
        otf = [G("a", "CMR10", 9.963)] * 1600 + [G("x", "TeXGyreBonumMath-Regular", 9.963)] * 60
        self.assertIn("{8.04}", judge.math_sizes(otf + S("2", "TeXGyreBonumMath-Regular", 8.01, 5,
                                                         base=("x", "TeXGyreBonumMath-Regular", 9.963))))
        # a smaller block's scripts are its own: e_{12} in a table at 8.1 bp beside 76 text letters of that size
        # (eqlists 1306.1660 p3) do not vote the body's scriptscript size; a script's own scripts do, though its size
        # has text letters (heldout157 lib:58b03e9a7cdb p263, Times scripts at 7.37 bp, digits at 5.98 on them)
        small = [G("e", "LinLibertineT", 7.0)] * 100 + S("2", "LinLibertineT", 4.9, 24, base=("e", "LinLibertineI", 7.0))
        self.assertIn("{7.3}{5.5}", judge.math_sizes(letters + small))         # newtxmath's own, not the table's 4.92
        nested = [g for i in range(24) for g in (("x", 100 + 30 * i, 100, 0, 0, 0, 0, "LibertineMathMI", 8.966),
                                                  ("n", 106 + 30 * i, 103, 0, 0, 0, 0, "LinLibertineI", 7.0),
                                                  ("2", 111 + 30 * i, 105, 0, 0, 0, 0, "LinLibertineT", 4.9))]
        self.assertIn("{7.3}{4.92}", judge.math_sizes(letters + [G("e", "LinLibertineT", 7.0)] * 100 + nested))
        # a footnote's digits stay out by its letters
        self.assertEqual(judge.math_sizes(base + S("1", "LinLibertineT", 7.273, 30)
                                          + [G("e", "LinLibertineT", 7.273)] * 200), "", "footnote")

    def test_a_text_faces_letters_vote_the_scriptscript_size(self):
        # held-out fncom-16-1078150 p3, maths set in MinionPro: the second level is the 1 of a_{r_1}, the r of e_{a_r} and
        # the n of 2^{2^n}, at 5.98 bp. No maths letter, one digit: half the body size was declared, 4.5 pt for 6
        G, S = self.glyph, self.scripted
        page = [G("a", "MinionPro-Regular", 8.966)] * 400 + S("1", "MinionPro-Regular", 7.572, 30,
                                                               base=("e", "MinionPro-It", 8.966))
        def nested(ch, face, x):
            return [("e", x, 900, 0, 0, 0, 0, "MinionPro-It", 8.966), ("a", x + 4, 902, 0, 0, 0, 0, "MinionPro-It", 7.572),
                    (ch, x + 8, 903, 0, 0, 0, 0, face, 5.978)]
        second = nested("1", "MinionPro-Regular", 100) + nested("r", "MinionPro-It", 200) + nested("n", "MinionPro-It", 300)
        self.assertIn("{7.6}{6}", judge.math_sizes(page + second))
        self.assertIn("{7.6}{4.5}", judge.math_sizes(page + second[:6]), "two are too few")
        # straight off the body they are its scripts, and say nothing of the second level
        first = [g for i in range(4) for g in nested("r", "MinionPro-It", 100 + 50 * i) if g[8] != 7.572]
        self.assertIn("{7.6}{4.5}", judge.math_sizes(page + first))
        # beside a MathTime glyph a digit is in `mathtime_scripts`, not in the digits' vote: it counts here
        mt = lambda g: (*g[:3], g[1], g[2] - 5, g[1] + 3, g[2], *g[7:])
        near = [mt(g) for g in second] + [mt(("=", 106, 900, 0, 0, 0, 0, "ABCDEF+MTSY", 8.966))]
        self.assertEqual([c[0] for c in judge.mathtime_scripts(near, 8.966)].count("1"), 1, "the fixture has one")
        self.assertIn("{7.6}{6}", judge.math_sizes(page + near))

    def test_a_text_faces_raised_letters_are_scripts_not_text(self):
        # held-out lib:5eaca668d00e p12: E^{Cliff}_{min} and E^{GW}_{min}, 21 Times-Roman script letters and 5 script
        # digits at 6.974 bp beside Times-Italic E at 9.963. Counted as text they vetoed the digits' vote, and
        # mathptmx's 7.4 pt set the scripts (21 glyph findings)
        G, S = self.glyph, self.scripted
        page = [G("a", "Times-Roman", 9.963)] * 400 + S("C", "Times-Roman", 6.974, 21, base=("E", "Times-Italic", 9.963))
        self.assertIn("{10.0004}{10.0004}{7}{5}", judge.math_sizes(page + S("2", "Times-Roman", 6.974, 5, x0=2000,
                                                                       base=("E", "Times-Italic", 9.963))))
        # beside 18 unraised Times letters at that size, as on the page: the raised letters vote with the 5 digits
        unraised = [G("e", "Times-Roman", 6.974)] * 18
        self.assertIn("{10.0004}{10.0004}{7}{5}", judge.math_sizes(page + unraised + S("2", "Times-Roman", 6.974, 5,
                                                                       x0=2000, base=("E", "Times-Italic", 9.963))))
        # a text face's raised letters alone do not vote: \textsuperscript's and an operator's are raised as well
        self.assertEqual(judge.math_sizes(page), "", "the letters alone")
        # a block's text at that size is still text, and its size no script size
        self.assertEqual(judge.math_sizes([G("a", "Times-Roman", 9.963)] * 400 + [G("e", "Times-Roman", 6.974)] * 200
                                          + S("2", "Times-Roman", 6.974, 5, base=("E", "Times-Italic", 9.963))), "")

    # eqlists T1 records exact on bc35274 and flagged on 6cf21a3 (counts and bp as mutool gives them on those pages)
    def test_a_limits_letters_vote_though_nothing_raises_them(self):
        # arxiv.2210.07763 p5, 9 pt newtx-Libertine: \sum_{cls' \in CLS}, 12 LibertineMathMI7 letters at 7.273 under
        # their operators, none raised. Counting raised letters only, nothing was declared (residual 0.1833)
        G = self.glyph
        ac = [G("a", "LinLibertineT", 9.056)] * 1000 + [G("x", "LibertineMathMI", 8.966)] * 88
        self.assertEqual(judge.math_sizes(ac + [G("c", "LibertineMathMI7", 7.273)] * 12),
                         r"\DeclareMathSizes{9.0000}{9.0000}{7.3}{5.5}")

    def test_a_smaller_blocks_scripts_vote_not_for_the_body(self):
        # eqlists T1 arxiv.1404.2443 p1, 11 pt CM (exact on e9f5240, 0.0769 on 6ec923f): a 10 pt abstract's \lfloor
        # n_7 \rfloor, 2 CMMI7 n raised off CMEX10 at 9.963, and min(n,m)'s 3 unraised CMMI7, voted 7 pt scripts for the
        # 10.95 pt body, whose P^\circ prints its circle in CMSY8. A raised letter votes with the unraised only where
        # it is raised off the body's size
        G, S = self.glyph, self.scripted
        page = ([G("a", "CMR10", 10.909)] * 700 + [G("P", "CMMI10", 10.909)] * 17 + [G("a", "CMR10", 9.963)] * 600
                + [G("n", "CMMI7", 6.974)] * 3)
        self.assertEqual(judge.math_sizes(page + S("n", "CMMI7", 6.974, 2, base=("⌊", "CMEX10", 9.963))), "")
        self.assertIn("{7}", judge.math_sizes(page + S("n", "CMMI7", 6.974, 2, base=("P", "CMMI10", 10.909))))

    def test_a_smaller_blocks_maths_letters_are_vetoed_by_its_text_at_a_near_size(self):
        # eqlists T1 arxiv.2110.03469 p21, Times (exact on e9f5240, 0.0556 on 6ec923f): a 9 pt block's 12 unraised
        # CMMI9 at 8.966 bp declared 9 pt scripts; its Times text prints at 9.0 and 9.06 bp, never 8.966, so the
        # exact-size veto saw none. The 7 pt subscript 0 of n_0 was set at 9 and flagged
        G = self.glyph
        page = [G("a", "NimbusRomNo9L-Regu", 9.963)] * 1000 + [G("x", "CMMI10", 9.963)] * 45
        block = [G("e", "NimbusRomNo9L-Regu", 9.0)] * 38 + [G("e", "NimbusRomNo9L-Regu", 9.06)] * 115
        self.assertEqual(judge.math_sizes(page + block + [G("x", "CMMI9", 8.966)] * 12), "")
        self.assertIn("{9}", judge.math_sizes(page + [G("x", "CMMI9", 8.966)] * 12))   # no text there: a vote

    def test_a_scaled_diagrams_letters_vote_on_no_script_size(self):
        # arxiv.2002.06055 p182 and p385 (eqlists near misses, exact on 6cf21a3): a scaled tikz-cd diagram's 9 CMMI10
        # letters at 7.89 bp, and 7 at 9.343 each carrying a script; unraised, they declared 7.92 and 9.38 pt scripts
        G, S = self.glyph, self.scripted
        page = [G("a", "CMR10", 9.963)] * 785 + [G("x", "CMMI10", 9.963)] * 30
        self.assertEqual(judge.math_sizes(page + [G("f", "CMMI10", 7.89)] * 9), "")
        carry = S("1", "CMR7", 6.974, 7, base=("f", "CMMI10", 9.343))
        self.assertEqual(judge.math_sizes(page + carry), "")
        # unscaled and carrying nothing, a limit's letters vote
        self.assertIn("{6.8}", judge.math_sizes(page + [G("f", "CMMI7", 6.776)] * 9))

    def test_a_raised_size_is_vetoed_by_the_text_only_where_all_its_letters_are_fewer(self):
        # arxiv.2103.01507 p76: 40 CMMI7 at 6.974, 13 of them raised (holim_{i \in I}'s are limits), beside a 7 pt
        # running header's 22 CMR7 capitals; and 40 CMMI7 at 6.276, a 9 pt block's scripts, 10 raised. The 13 were
        # vetoed by the header, and 6.3 pt scripts declared (2 rows 0 -> 0.31)
        G, S = self.glyph, self.scripted
        ac = [G("a", "CMR10", 9.963)] * 1222 + [G("A", "CMR7", 6.974)] * 22 + [G("x", "CMMI10", 9.963)] * 38
        ac += S("n", "CMMI7", 6.974, 13, base=("x", "CMMI10", 9.963)) + [G("i", "CMMI7", 6.974)] * 27
        ac += S("n", "CMMI7", 6.276, 10, base=("x", "CMMI10", 8.966), x0=2000) + [G("i", "CMMI7", 6.276)] * 30
        self.assertIn("{10.0004}{10.0004}{7}{", judge.math_sizes(ac))
        # its letters fewer than the header's: the header's size is no script size
        few = [c for c in ac if c[7:] != ("CMMI7", 6.974) or c[1]]
        self.assertIn("{6.3}", judge.math_sizes(few))

    def test_a_text_faces_raised_letters_vote_only_beside_digits_of_their_size(self):
        # arxiv.2002.05993 p6: 10 CMMI7 scripts at 6.974, vetoed by 44 letters of a 7 pt text; Helvetica's raised \inf
        # at 6.738 bp (sans operator names) declared 7.22 pt scripts with its \inf at 7.19 (residual 0.0455)
        G, S = self.glyph, self.scripted
        ac = [G("a", "CMR10", 9.963)] * 1280 + [G("x", "CMMI10", 9.963)] * 11 + [G("e", "CMR7", 6.974)] * 44
        ac += S("n", "CMMI7", 6.974, 10, base=("x", "CMMI10", 9.963))
        self.assertEqual(judge.math_sizes(ac + S("i", "Helvetica", 6.738, 6, base=("x", "CMMI10", 9.963), x0=2000)), "")
        # 3 raised \inf letters at each of two sizes beside 2 digits at each: too few to vote with them
        two = (S("i", "Helvetica", 6.738, 3, base=("x", "CMMI10", 9.963), x0=2000)
               + S("i", "Helvetica", 7.189, 3, base=("x", "CMMI10", 9.963), x0=3000)
               + S("1", "Helvetica", 6.738, 2, base=("x", "CMMI10", 9.963), x0=4000)
               + S("1", "Helvetica", 7.189, 2, base=("x", "CMMI10", 9.963), x0=5000))
        self.assertEqual(judge.math_sizes(ac + two), "")
        # digits vote where letters cannot tell
        self.assertIn("{6.76}", judge.math_sizes(ac + S("1", "Helvetica", 6.738, 6, base=("x", "CMMI10", 9.963), x0=2000)))

    def test_digits_against_a_text_faces_raised_letters_declare_nothing(self):
        # arxiv.1801.06136 p5, Times maths italics: 33 raised at 7.372 bp (mathptmx's 7.4 pt) and 5 digits at 6.974.
        # 7 pt declared set the 7.4 pt ones (2 rows 0 -> 0.09, 0.14); the page's package sets both
        G, S = self.glyph, self.scripted
        ac = [G("a", "NimbusRomNo9L-Regu", 10.062)] * 400
        ac += S("k", "NimbusRomNo9L-ReguItal", 7.372, 33, base=("c", "NimbusRomNo9L-ReguItal", 10.062))
        digits = S("1", "NimbusRomNo9L-Regu", 6.974, 5, base=("c", "NimbusRomNo9L-ReguItal", 10.062), x0=2000)
        self.assertEqual(judge.math_sizes(ac + digits), "")
        # arxiv.1801.06136 p4: raised Times maths italics at both sizes (30 at 6.974, 21 at 7.372) and digits at both:
        # whichever is declared sets the other wrong
        both = (S("j", "NimbusRomNo9L-ReguItal", 6.974, 30, base=("c", "NimbusRomNo9L-ReguItal", 10.062), x0=4000)
                + S("n", "NimbusRomNo9L-ReguItal", 7.372, 21, base=("c", "NimbusRomNo9L-ReguItal", 10.062), x0=6000)
                + S("1", "NimbusRomNo9L-Regu", 6.974, 8, base=("c", "NimbusRomNo9L-ReguItal", 10.062), x0=8000)
                + S("1", "NimbusRomNo9L-Regu", 7.372, 6, base=("c", "NimbusRomNo9L-ReguItal", 10.062), x0=9000))
        self.assertEqual(judge.math_sizes(ac[:400] + both), "")
        self.assertIn("{7}", judge.math_sizes(ac[:400] + both[:60] + both[102:]), "one size: the digits' and letters'")
        # where the letters sit at the digits' size, one script size (lib:5eaca668d00e p12)
        same = S("k", "NimbusRomNo9L-ReguItal", 6.974, 33, base=("c", "NimbusRomNo9L-ReguItal", 10.062))
        self.assertIn("{7}", judge.math_sizes(ac[:400] + same + digits))

    def test_eulers_8pt_eurm10_is_a_script_design(self):
        # amsfonts' ueur.fd takes eurm10 from 8 pt (arxiv.1407.4737 p18, 11 pt: 40 EURM10 scripts at 7.97 bp beside
        # 34 EURM7 at 6.97 of a 10 pt part); left out as "scaled", 7 pt scripts were declared and its digits flagged
        ac = [self.glyph("a", "URWPalladioL-Roma", 10.909)] * 400 + [self.glyph("x", "EURM10", 10.909)] * 95
        ac += self.scripted("n", "EURM10", 7.97, 40, base=("x", "EURM10", 10.909))
        ac += self.scripted("k", "EURM7", 6.974, 34, base=("x", "EURM10", 9.963))
        got = judge.math_sizes(ac)
        self.assertIn("{8}", got)
        self.assertFalse(judge.scaled_design("EURM10", 7.97))
        self.assertTrue(judge.scaled_design("CMMI10", 7.97), "CM's cmmi10 starts at 10 pt")
        self.assertTrue(judge.scaled_design("EURM10", 7.472), "below Euler's 8 pt it is scaled")

    def test_a_scaled_body_font_is_no_script(self):
        # eqlists unplaced arxiv.2103.01507 p288: 33 CMMI10 at 7.47 bp (a small block's maths) outvoted 25 CMMI7 at
        # 6.97, and 7.5 pt scripts were declared
        ac = [self.glyph("a", "CMR10", 9.963)] * 400 + [self.glyph("x", "CMMI10", 9.963)] * 60
        ac += [self.glyph("x", "CMMI10", 7.472)] * 33 + self.scripted("n", "CMMI7", 6.974, 25, base=("x", "CMMI10", 9.963))
        got = judge.math_sizes(ac)
        self.assertIn("{7}", got)
        self.assertNotIn("{7.5}", got)
        self.assertTrue(judge.scaled_design("ABCDEF+CMMI10", 7.472))
        self.assertFalse(judge.scaled_design("CMMI7", 6.974), "its own design")
        self.assertFalse(judge.scaled_design("CMMI10", 9.963))
        self.assertFalse(judge.scaled_design("CMSY10", 8.6), "0.86 of 10: still the 10 pt design's range")
        self.assertFalse(judge.scaled_design("Times-Italic", 6.974), "no design size in its name")
        # a page reduced as a whole: its scripts are scaled CMMI12 and nothing else (held-out lib:5eaca668d00e p12)
        ac = [self.glyph("a", "CMR12", 8.966)] * 400 + [self.glyph("x", "CMMI12", 8.966)] * 60
        ac += self.scripted("x", "CMMI12", 6.941, 17, base=("x", "CMMI12", 8.966))
        self.assertIn("{6.97}", judge.math_sizes(ac))
        # a page that scales one CMMI10 for every size: its body letters at their design are no script design
        ac = [self.glyph("a", "CMR10", 9.963)] * 400 + [self.glyph("x", "CMMI10", 9.963)] * 60
        ac += self.scripted("x", "CMMI10", 6.974, 17, base=("x", "CMMI10", 9.963))
        self.assertIn("{7}", judge.math_sizes(ac))

    def test_too_few_second_scripts_take_latexs_table(self):
        # eqlists unplaced arxiv.1511.00652 p31: an 11 pt page's one CMSY6 infinity at 5.98, set at half of 10.95
        ac = [self.glyph("a", "CMR10", 10.909)] * 400 + [self.glyph("x", "CMMI10", 10.909)] * 60
        ac += self.scripted("k", "CMMI8", 7.97, 40, base=("x", "CMMI10", 10.909))
        two = lambda face, z: self.scripted("n", face, z, 2, base=("k", "CMMI8", 7.97), x0=3000)
        self.assertIn("{8}{6}", judge.math_sizes(ac + two("CMMI6", 5.978)))
        stray = ac + two("CMMI5", 4.981)                                # two cannot vote for another size
        self.assertIn("{8}{6}", judge.math_sizes(stray))
        # where the page's scripts are not its size's in LaTeX's table, half the body size, as before
        ac = [self.glyph("a", "CMR10", 10.909)] * 400 + [self.glyph("x", "CMMI10", 10.909)] * 60
        ac += self.scripted("k", "CMMI7", 6.974, 40, base=("x", "CMMI10", 10.909))
        self.assertIn("{7}{5.47}", judge.math_sizes(ac))

    def test_an_11pt_pages_7pt_scripts_vote(self):
        # held-out lib:cf848287cc59 p282: 43 CMMI7 at 6.97 under 10.91 bp text, 0.637 of it
        ac = [self.glyph("a", "CMR10", 10.913)] * 400 + [self.glyph("x", "CMMI10", 10.913)] * 60
        ac += self.scripted("N", "CMMI7", 6.972, 43, base=("x", "CMMI10", 10.913))
        self.assertIn("{7}", judge.math_sizes(ac))

    def test_an_opentype_maths_page_takes_three_designs(self):
        # held-out Chats-5 p6: LatinModernMath at 13.06 pt, its script alternates (the 7 pt design) at 9.14
        d = judge.otf_designs(13.06, 9.14, 6.53)
        self.assertIn("<-7.84> lmmi5 <7.84-11.1> lmmi7 <11.1-> lmmi10", d)
        self.assertIn("rm-lmr7", d)
        self.assertIn(r"\DeclareSymbolFont{letters}{OML}{lmfm}{m}{it}", d)
        self.assertEqual([judge.style(n) for n in ("lmmi7", "lmsy10", "lmex10")], ["xi", "x", "x"])

    def test_maths_letters_alone_still_vote(self):
        self.assertIn("{8}", judge.math_sizes(self.page(0)))

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_scaled_cmex_is_cmex10(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-cmex-") as d:
            for name, opt, more in (("nine", "9pt", ""), ("ten", "10pt", ""),
                                    ("two", "9pt", "{\\large \\[ \\sum_{k=1}^n k \\]}")):
                with open(os.path.join(d, name + ".tex"), "w") as fh:
                    # CMEX10 scaled to the maths size, as an older LaTeX printed the 9 pt pages (today's takes CMEX9)
                    fh.write("\\documentclass[%s]{extarticle}" % opt + judge.CMEX_SCALED
                             + "\\pagestyle{empty}\\begin{document}Eine Summe \\[ \\sum_{k=1}^n k \\]" + more
                             + "\\end{document}\n")
                subprocess.run(["pdflatex", "-interaction=nonstopmode", name + ".tex"], cwd=d, capture_output=True)
            if not os.path.exists(os.path.join(d, "nine.pdf")):
                self.skipTest("needs extarticle")
            self.assertTrue(judge.scaled_cmex(os.path.join(d, "nine.pdf"), 1))
            self.assertFalse(judge.scaled_cmex(os.path.join(d, "ten.pdf"), 1))
            # at one size, the page's CMEX10 is fixed at it; at two, it scales with the maths
            self.assertIn(judge.CMEX_FIXED % "9.000", judge.font_preamble(os.path.join(d, "nine.pdf"), 1)[1])
            self.assertEqual(len(judge.cmex_sizes(os.path.join(d, "two.pdf"), 1)), 2)
            self.assertIn(judge.CMEX_SCALED, judge.font_preamble(os.path.join(d, "two.pdf"), 1)[1])

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_a_line_of_maths_above_the_text_is_set_at_the_text_size(self):
        """\\textbf in maths is at the text size: on a page with 9.5 pt text and 10 pt maths, a right
        \\textbf{S}(x+y) set with its line at 10 pt was flagged (arxiv.2202.09464v1 p17)"""
        with tempfile.TemporaryDirectory(prefix="test-judge-mtext-") as d:
            body = ("\\fontsize{9.5}{12}\\selectfont " + "Some words of the text stand here to carry its size. " * 6
                    + "$" + "a_{1}-b_{n}+c_{i}-d_{2}+e+" * 4 + "f$ \\par ")
            maths = "\\textbf{SMS}(x+y+z+u+v)=a+b+c+d"
            pre = "\\usepackage{fix-cm}\\DeclareMathSizes{9.5}{10}{7}{5}\n"
            page = body + "\\vspace{20pt}\\noindent $" + maths + "$"
            _accent_case(d, "whole", page, "x", pre)                   # the page; then its last line alone as reading
            pdf = os.path.join(d, "whole", "page.pdf")
            ac = judge.chars(pdf, 1, 1)[0]
            self.assertIsNotNone(judge.maths_over_text(ac))
            y = max(c[2] for c in ac)
            ln = [c for c in ac if abs(c[2] - y) < 2]
            wpt, hpt = judge.page_size(pdf, 1)
            reg = {"top_left_x": int(min(c[3] for c in ln) * 10) - 10, "top_left_y": int(min(c[4] for c in ln) * 10) - 10,
                   "width": int((max(c[5] for c in ln) - min(c[3] for c in ln)) * 10) + 20,
                   "height": int((max(c[6] for c in ln) - min(c[4] for c in ln)) * 10) + 20}
            lj = os.path.join(d, "r.lines.json")
            with open(lj, "w") as fh:
                json.dump({"pages": [{"page": 1, "page_width": round(wpt * 10), "page_height": round(hpt * 10), "lines": [
                    {"type": "math", "text": "\\[" + maths + "\\]", "region": reg}]}]}, fh)
            out = io.StringIO()
            os.makedirs(os.path.join(d, "w2"))
            res = judge.judge(pdf, 1, lj, os.path.join(d, "w2"), out=out, route="glyph")
            g = [x for x in out.getvalue().splitlines() if x.startswith("G ")]
            self.assertEqual(len(g), len(ln), out.getvalue()[-600:])
            self.assertEqual([x for x in g if x.split()[1:3] == ["L0", "S"] and int(x.split()[5]) > 20], [])
            self.assertEqual(res["glyph"], 0, g)

    def test_maths_above_the_text_is_declared_at_its_own_size(self):
        # arxiv.2202.09464v1 p17: Palladio at 9.5 bp, CMMI10 at 9.963, scripts CMMI7 at 6.974
        g = lambda n, f, z: [("x", 0, 0, 0, 0, 1, 1, f, z)] * n
        page = (g(2000, "AB+URWPalladioL-Roma", 9.5) + g(600, "CD+CMMI10", 9.963) + g(200, "EF+CMMI7", 6.974)
                + g(184, "GH+CMSY10", 9.963))
        self.assertEqual(judge.maths_over_text(page), (9.5, 9.963))
        self.assertIn("\\DeclareMathSizes{9.5356}{10.0004}", judge.math_sizes(page))
        same = g(2000, "AB+URWPalladioL-Roma", 9.5) + g(600, "CD+CMMI10", 9.5) + g(200, "EF+CMMI7", 6.65)
        self.assertIsNone(judge.maths_over_text(same), "maths at the text size")
        few = g(2000, "AB+URWPalladioL-Roma", 9.5) + g(19, "CD+CMMI10", 9.963)
        self.assertIsNone(judge.maths_over_text(few), "too few to tell")
        big = g(2000, "AB+URWPalladioL-Roma", 9.5) + g(600, "CD+CMMI12", 11.5)
        self.assertIsNone(judge.maths_over_text(big), "a heading's maths, 21% above")
        # outside arxiv.2104.05122 p11: a card picture's A, K, Q, J in CMMI12 at 11.357 bp beside its CMR12 digits and
        # Dingbats suits; the text and its maths (CMMI10, CMSY10, FdSymbol) at 9.963. Raised letters alone are no maths
        cards = (g(2331, "AB+NimbusRomNo9L-Regu", 9.9626) + g(24, "CD+CMMI12", 11.357) + g(7, "EF+CMMI10", 9.9626)
                 + g(18, "GH+CMR12", 11.357) + g(36, "IJ+Dingbats", 11.357) + g(108, "KL+FdSymbolF-Book", 9.9626)
                 + g(4, "MN+CMSY10", 9.9626))
        self.assertIsNone(judge.maths_over_text(cards), "a figure's letters")
        lines = cards + g(3, "OP+CMSY10", 11.357)
        self.assertEqual(judge.maths_over_text(lines), (9.9626, 11.357), "with its maths symbols the maths is above")
        self.assertIsNone(judge.maths_over_text(cards + g(2, "OP+CMSY10", 11.357)), "too few of them")

    def test_a_page_with_a_second_cmex_design_keeps_cmex_scaled(self):
        # held-out sigma26-090 p28: CMEX10 at 10.91 bp in the body, CMEX9 at 8.97 in a footnote
        st = '<font name="AB+CMEX10" size="10.9091"><char c="x"/><font name="CD+CMEX9" size="8.9664"><char c="y"/>'
        old = judge.stext
        try:
            judge.stext = lambda pdf, pages: st
            self.assertEqual(judge.cmex_sizes("p.pdf", 1), ["9.000", "10.950"])
            judge.stext = lambda pdf, pages: st.split("<font name=\"CD")[0]
            self.assertEqual(judge.cmex_sizes("p.pdf", 1), ["10.950"])
        finally:
            judge.stext = old

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_a_cmex10_at_the_text_size_under_10_pt_maths_is_set_at_its_own_size(self):
        """a page whose CMEX10 is at 9.5 bp while its maths letters are CMMI10 at 10 pt (arxiv.2202.09464v1 p7, a 9.5 bp
        Palatino page): a correct display \\sum, its cmex scaled to the line's 10 pt, was flagged at solid 395"""
        with tempfile.TemporaryDirectory(prefix="test-judge-cmexfix-") as d:
            line = "Eine Summe $\\displaystyle\\sum_{i=1}^{n} x_i$ hier."
            pre = ("\\DeclareFontFamily{OMX}{cmexp}{}\\DeclareFontShape{OMX}{cmexp}{m}{n}{<-> sfixed * [9.5] cmex10}{}"
                   "\\DeclareSymbolFont{largesymbols}{OMX}{cmexp}{m}{n}\n")      # cmex10 is preloaded at 10 pt
            res, out = _accent_case(d, "fix", line, line.replace("$\\displaystyle", "\\(\\displaystyle").replace("x_i$", "x_i\\)"),
                                    pre, "glyph")
            self.assertEqual(judge.cmex_sizes(os.path.join(d, "fix", "page.pdf"), 1), ["9.500"])
            g = [ln for ln in out if ln.startswith("G ") and "CMEX10" in ln]
            self.assertEqual(len(g), 1, out)
            self.assertEqual((res["glyph"], g[0].split()[8]), (0, "0"), g)


class JudgePageGeometry(unittest.TestCase):
    """a display set at the page's own geometry (`page_geometry`): its \\tag at the region's right edge, its rows at the
    page's pitch, not at TeX's in a 60 cm box (coordinator, 2026-12-12)"""

    @staticmethod
    def g(ch, x, y, size=10.0):
        return (ch, x, y, x, y - 7, x + 5, y, "CMR10", size)

    @staticmethod
    def two_rows(tall, dy=0.0, pitch=10.0, dx=0.0):
        """two rows of a..h, `pitch` apart, their letters' x interleaved, `tall` the quads' height; dx moves row 2"""
        return sorted([(ch, 10.0 * i + r * (3 + dx), 100 + dy + r * pitch, 10.0 * i + r * (3 + dx),
                        100 + dy + r * pitch - 0.7 * tall, 10.0 * i + 5 + r * (3 + dx),
                        100 + dy + r * pitch + 0.3 * tall, "CMMI10", 10.0)
                       for r, row in enumerate(("abcdefgh", "stuvwxyz")) for i, ch in enumerate(row)],
                      key=lambda c: c[1])

    def test_a_chained_side_is_cut_at_the_others_rows(self):
        a = self.two_rows(9.0)
        b = self.two_rows(12.0, dy=40.0, dx=-6.0)                     # taller quads chain; row 2 starts left of row 1
        self.assertEqual((len(judge.bands(a)), len(judge.bands(b))), (2, 1))
        self.assertGreater(len(judge.sequence_pairs(a, b)[1]), 0, "the x order leaves glyphs unpaired")
        for ca, cb in ((a, b), (b, a)):                               # either side may be the one that chains
            ra, rb, pairs, ua, ub, by_row = judge.choose_order(ca, cb)
            self.assertEqual((len(pairs), len(ua), len(ub), by_row), (16, 0, 0, 1))
            self.assertTrue(all(p[0] == q[0] for p, q in pairs))
        self.assertIsNone(judge.printed_rows(b, b), "chained on both sides: no rows to cut at")
        other = [("9",) + c[1:] for c in b]
        self.assertIsNone(judge.printed_rows(a, other), "no equal character to carry the rows over")

    def test_an_end_behind_a_row_break_closes_nothing(self):
        """eqlists, arxiv.2012.15581 p10: "\\mathbb R\\\\end{aligned}" is a row break and the word end. The \\end
        was found from the second backslash, and looking for the row break before it raised AttributeError"""
        a = "\\begin{aligned}a &= b \\\\ c &= d"
        self.assertIsNone(judge.display_rows(a + "\\\\end{aligned}"))
        self.assertIsNone(judge.display_rows("\\\\begin{aligned}a \\\\ c\\end{aligned}"))
        t = a + "\\\\\\end{aligned}"                  # a row break, then the real \\end
        self.assertEqual([t[p:q] for p, q, *_ in judge.display_rows(t)[3]], ["\\\\"])

    def test_rows(self):
        r = judge.display_rows
        t = "\\[\\begin{aligned}a&=b\\\\[3pt]c&=\\sqrt{d\\\\e}\\\\\\end{aligned}\\]"
        env, start, end, cuts = r(t)
        self.assertEqual((env, [t[i:j] for i, j in cuts]), ("aligned", ["\\\\[3pt]"]))   # not in a group, not the last
        self.assertIsNone(r("\\[\\begin{aligned}a&=\\begin{matrix}1\\\\2\\end{matrix}\\\\b\\end{aligned}\\]"), "nested")
        self.assertIsNone(r("\\[\\begin{matrix}1\\\\2\\end{matrix}\\]"), "a matrix is no alignment")
        self.assertIsNone(r("\\[\\begin{aligned}a&=b\\end{aligned}\\]"), "one row")

    def test_baselines(self):
        g, f = self.g, judge.row_baselines
        rows = [g("=", 50, 100), g("=", 50, 118.3), g("=", 80, 118.35)]
        frac = [g("a", 60, 93), g("b", 60, 107)]                       # a display fraction's, off the rows' baselines
        self.assertEqual([round(y, 1) for y in f(rows + frac, 2, 10)], [100, 118.3])
        self.assertIsNone(f(rows + frac, 3, 10), "two rows on the page, three in the reading")
        self.assertEqual(f([g("a", 1, 100), g("b", 1, 115), g("n", 9, 118, 7)], 2, 10), [100, 115])   # no signs
        self.assertIsNone(f([g("=", 1, 100), g("=", 1, 104)], 2, 10), "4 pt apart: no rows of 10 pt")

    def test_the_tag_is_on_the_page(self):
        g, f = self.g, judge.tag_on_page
        tag = [g("(", 300, 100), g("1", 306, 100), g(")", 312, 100)]
        self.assertTrue(f([g("x", 50, 100)] + tag))
        self.assertTrue(f([g("x", 298, 80)] + tag), "another row may reach as far")
        self.assertFalse(f([g("f", 294, 100)] + tag), "f(1)")
        self.assertFalse(f([g("x", 50, 100)]))
        t = "\\[x\\tag{1}\\]"
        self.assertIn("\\inktagged{301.125pt}", judge.page_geometry(t, [g("x", 50, 100)] + tag, 10, 300))
        self.assertEqual(judge.page_geometry(t, [g("x", 50, 100)], 10, 300), t)

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_a_tagged_two_row_display(self):
        # board lib:3fe71b4ef018 p328's (14.4.15): 6 glyphs unpaired on each side with the tag at 60 cm
        rows = ("A &= -\\frac{1}{\\rho^{2}}(Q\\cos\\delta + NQ\\sin\\delta)c\\,dt\\\\ "
                "&\\quad + \\frac{1-\\cos\\vartheta}{\\rho^{2}}Q\\biggl[-\\rho^{2}\\sin\\delta + 2r\\frac{Nh}{Mc}\\cos\\delta\\biggr]d\\phi")
        with tempfile.TemporaryDirectory(prefix="test-judge-tag-") as d:
            for name, read in (("star", "\\begin{align*}" + rows + "\\tag{14.4.15}\\end{align*}"),
                               ("inner", "\\[\\begin{aligned}" + rows + "\\end{aligned}\\tag{14.4.15}\\]")):
                res, out = _accent_case(d, name, read, read, "\\usepackage{amsmath}\n", "glyph", "math")
                self.assertEqual((res["not_compiled"], res["unpaired_A"], res["unpaired_B"], res["glyph"]), (0, 0, 0, 0), out)
                boxes = judge.chars(os.path.join(d, name, "w", "lines.pdf"), 1, 9)[-1]
                self.assertLess(max(c[5] for c in boxes) - min(c[3] for c in boxes), 600, "the tag at the page's margin")

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_rows_take_the_pages_pitch(self):
        rows = "a &= b + c\\\\%s d &= \\tfrac{1}{2} + f\\\\%s g &= h + k"
        with tempfile.TemporaryDirectory(prefix="test-judge-pitch-") as d:
            page = "\\[\\begin{aligned}" + rows % ("[6pt]", "[1pt]") + "\\end{aligned}\\]"
            for name, a, z in (("inner", "\\[\\begin{aligned}", "\\end{aligned}\\]"), ("star", "\\begin{align*}", "\\end{align*}")):
                res, out = _accent_case(d, name, page, a + rows % ("", "") + z, "\\usepackage{amsmath}\n",
                                        "glyph", "math")
                self.assertEqual((res["not_compiled"], res["unpaired_A"], res["misplaced"], res["glyph"]), (0, 0, 0, 0), out)
                ys = lambda cs: sorted({round(c[2], 1) for c in cs if c[0] == "="})
                pa = ys(judge.chars(os.path.join(d, name, "page.pdf"), 1, 1)[0])
                pb = ys(judge.chars(os.path.join(d, name, "w", "lines.pdf"), 1, 9)[-1])
                self.assertEqual((len(pa), len(pb)), (3, 3), (pa, pb))
                for k in (1, 2):
                    self.assertAlmostEqual(pa[k] - pa[k - 1], pb[k] - pb[k - 1], delta=0.15)


class JudgeMathTimeParens(unittest.TestCase):
    """MathTime prints maths ( ) from Times-Roman; mathptmx's operators font takes CM's (held-out lib:55414ef637fe p63:
    40 maths parens flagged)"""

    def test_urws_italic_is_told_from_another_design(self):
        # the page's own italic only where it is not URW's: lib:bdac87f1694c embeds URW's under the name Times-Italic
        urw, pal = (subprocess.run(["kpsewhich", n], capture_output=True, text=True).stdout.strip()
                    for n in ("utmri8a.pfb", "uplri8a.pfb"))
        if not (urw and pal and shutil.which("fontforge")):
            self.skipTest("needs utmri8a.pfb, uplri8a.pfb and fontforge")
        self.assertTrue(judge.urw_italic(urw))
        self.assertFalse(judge.urw_italic(pal))

    def test_only_where_mathtime_has_no_parens_of_its_own(self):
        st = ('<font name="AB+Times-Roman" size="9.96"><char c="(" x="1"/><char c="a" x="2"/>'
              '<font name="CD+MTMI" size="9.96"><char c="x" x="3"/>')
        old = judge.stext
        try:
            judge.stext = lambda pdf, pages: st
            self.assertEqual(judge.times_parens("p.pdf", 1), {"("})
            judge.stext = lambda pdf, pages: st + '<char c="(" x="4"/>'   # a ( in MTMI: an older MathTime's own
            self.assertEqual(judge.times_parens("p.pdf", 1), set())
            judge.stext = lambda pdf, pages: '<font name="CD+MTMI" size="9.96"><char c="x" x="3"/>'
            self.assertEqual(judge.times_parens("p.pdf", 1), set(), "no ( at all")
            judge.stext = lambda pdf, pages: ('<font name="AB+Times-Roman" size="9.96"><char c="(" x="1"/>'
                                              '<font name="CD+CMR10" size="9.96"><char c="(" x="3"/>')
            self.assertEqual(judge.times_parens("p.pdf", 1), set(), "a mathptmx page's maths ( ) are CMR's")
        finally:
            judge.stext = old

    def test_a_times_page_without_tex_brackets_takes_times_own(self):
        # outside lib:2ffb2566c9f4 p79: Times text, Symbol maths, ( ) and [ ] in Times-Roman only
        times = ('<font name="AB+Times-Roman" size="9.96"><char c="(" x="1"/><char c="[" x="2"/>'
                 '<font name="CD+Symbol" size="9.96"><char c="=" x="3"/>')
        old = judge.stext
        try:
            judge.stext = lambda pdf, pages: times
            self.assertEqual(judge.times_parens("p.pdf", 1), {"(", "["})
            judge.stext = lambda pdf, pages: times + '<font name="EF+CMR10" size="9.96"><char c="[" x="4"/>'
            self.assertEqual(judge.times_parens("p.pdf", 1), {"("}, "a [ in CMR keeps mathptmx's [")
            judge.stext = lambda pdf, pages: times.replace("Times-Roman", "Times-Italic")
            self.assertEqual(judge.times_parens("p.pdf", 1), set(), "only upright Times speaks for an upright (")
        finally:
            judge.stext = old

    @unittest.skipUnless(shutil.which("pdflatex"), "needs pdflatex")
    def test_brackets_alone_compile(self):
        # [ ] in Times and ( ) in CM: T_BRACKETS without MT_PARENS (held-out lib:58b03e9a7cdb p263 failed to compile)
        for pre in (judge.T_BRACKETS, judge.MT_PARENS + judge.T_BRACKETS):
            with tempfile.TemporaryDirectory(prefix="test-judge-tb-") as d:
                pdf, err, dropped = judge.compile_lines(["$[x] (y)$"], [10.0], judge.MATHPTMX + "\n" + pre, d)
                self.assertEqual((err, dropped), ({}, set()))
                with open(pdf[:-4] + ".log", errors="replace") as fh:
                    self.assertFalse("is not defined" in fh.read(), "the preamble names an undefined symbol font")
                if shutil.which("mutool"):
                    tr = subprocess.run(["mutool", "trace", pdf], capture_output=True, text=True).stdout
                    self.assertRegex(tr, r'font="[A-Z]{6}\+NimbusRomNo9L-Regu"[^>]*>\s*<g unicode="\["')

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_the_parens_are_times_and_letters_stay_maths(self):
        # only ( and ) move: a maths letter keeps its maths italic (a \\mathrm{x} still differs from $x$, S2)
        with tempfile.TemporaryDirectory(prefix="test-judge-mtp-") as d:
            with open(os.path.join(d, "p.tex"), "w") as fh:
                fh.write("\\documentclass{article}\\usepackage{mathptmx}" + judge.MT_PARENS +
                         "\\pagestyle{empty}\\begin{document}$f(x)$ $\\mathrm{x}$\\end{document}\n")
            subprocess.run(["pdflatex", "-interaction=nonstopmode", "p.tex"], cwd=d, capture_output=True, check=True)
            tr = subprocess.run(["mutool", "trace", os.path.join(d, "p.pdf"), "1"], capture_output=True, text=True).stdout
        font = {}
        for sp in re.split(r"<span ", tr)[1:]:
            f = re.search(r'font="([^"]*)"', sp)[1].split("+")[-1]
            for u in re.findall(r'unicode="([^"]*)"', sp):
                font.setdefault(u, set()).add(f)
        self.assertTrue(all(re.search(r"Nimbus|Times|ptm", f) for f in font["("] | font[")"]), font)
        self.assertEqual(len(font["x"]), 2, "the maths x and the \\mathrm x come from two fonts: " + str(font["x"]))


class JudgeTableRules(unittest.TestCase):
    """two equal long rules are a table's where MathPix reads a table there; without a MathPix reading, as before.
    Held-out lib:a9647f8e368f p267 prints one formula twice, and its four \\frac bars were dropped as tables"""
    W, H = 2400, 3000

    def bar(self, y):
        return [(x, yy) for x in range(1298, 1672) for yy in (y, y + 1)]

    def test_the_decision_is_mathpixs(self):
        rules = [self.bar(1360), self.bar(2694)]
        page = (self.W, self.H, bytes([255]) * (self.W * self.H))
        self.assertEqual(judge.table_rules(rules, page), {0, 1}, "no MathPix reading: as before")
        none = lambda a, b: judge.in_tables([], *judge.comp_centre(a)) and judge.in_tables([], *judge.comp_centre(b))
        self.assertEqual(judge.table_rules(rules, page, none), set(), "MathPix reads no table there")
        tab = [(1200, 1300, 1800, 2800)]
        inside = lambda a, b: judge.in_tables(tab, *judge.comp_centre(a)) and judge.in_tables(tab, *judge.comp_centre(b))
        self.assertEqual(judge.table_rules(rules, page, inside), {0, 1}, "both inside MathPix's table")
        rules3 = rules + [self.bar(2000)]
        self.assertEqual(judge.table_rules(rules3, page, none), {0, 1, 2}, "three equal rules: a table, as before")

    def test_mathpix_is_told_by_its_file(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-mpt-") as d:
            mp, ours = os.path.join(d, "a.json"), os.path.join(d, "b.json")
            page = {"page": 1, "image_id": "x", "page_width": 1000, "page_height": 1400,
                    "lines": [{"type": "table", "region": {"top_left_x": 100, "top_left_y": 200, "width": 300,
                                                           "height": 100}, "children": []}]}
            with open(mp, "w") as fh:
                json.dump({"pages": [page]}, fh)
            with open(ours, "w") as fh:
                json.dump({"source": "pdfminer-docmodel", "pages": [dict(page, lines=[])]}, fh)
            self.assertIsNone(judge.mathpix_tables([ours], 1, 72 * 1000 / judge.S))
            got = judge.mathpix_tables([ours, mp], 1, 1000 * 72 / 400)
            # page_width 1000 px over a page of 1000 * 72 / 400 pt: one lines.json px is one 400-grid px
            self.assertEqual([tuple(round(v) for v in t) for t in got], [(100, 200, 400, 300)])


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class JudgeBuiltUpPieces(unittest.TestCase):
    """a built-up delimiter's pieces are read under Unicode's code points on both sides: pdfTeX's say Adobe's private
    use (U+F8EB ...), a page's producer may say U+239B ... (held-out lib:daabfbd3281b p32: none paired)"""

    def test_pdftex_pieces_read_as_unicode(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-pieces-") as d:
            with open(os.path.join(d, "p.tex"), "w") as fh:
                fh.write("\\documentclass{article}\\pagestyle{empty}\\begin{document}"
                         "$\\left(\\rule{0pt}{80pt}\\right) \\left[\\rule{0pt}{80pt}\\right]$\\end{document}\n")
            subprocess.run(["pdflatex", "-interaction=nonstopmode", "p.tex"], cwd=d, capture_output=True, check=True)
            got = {c[0] for c in judge.chars(os.path.join(d, "p.pdf"), 1, 1)[0]}
        self.assertFalse({c for c in got if c.startswith("&#xf8")}, got)
        self.assertTrue({"&#x239b;", "&#x239d;", "&#x23a1;", "&#x23a3;"} <= got, got)


class OwnFontFamilies(unittest.TestCase):
    """every text family a page uses, each its own family (inkown, inkown2, ...): on held-out lib:a9db7ec66ffd p2 and
    lib:7fb3308a542d p15 (Times LT Std body, Formata headings) only the larger family was built, and Formata was set
    in a TeX stand-in (coordinator, 2026-12-02, ranking (c))"""

    def test_a_family_is_its_name_without_face_and_mt(self):
        for name, fam in (("ABCDEF+ArialMT", "Arial"), ("Arial-BoldMT", "Arial"), ("Arial,Bold", "Arial"),
                          ("TimesNewRomanPSMT", "TimesNewRoman"), ("TimesNewRomanPS-BoldMT", "TimesNewRoman"),
                          ("FormataOTF-Reg", "FormataOTF"), ("TimesLTStd-Italic", "TimesLTStd"),
                          ("HkdspqLpfnkjKhtxrsTimes-Italic", "Times"), ("FormataOTFMdIt", "FormataOTF"),
                          ("FormataOTFMd", "FormataOTF"), ("FormataOTFCond-Md", "FormataOTFCond"),
                          ("TimesTen-Roman", "TimesTen"), ("MinionPro-It", "MinionPro")):
            self.assertEqual(ownfont.group(name), fam, name)

    def test_sans_by_name(self):
        for name in ("FormataOTF", "ArialUnicodeMS", "Arial", "OfficinaSans", "LinotypeAperto", "TeXGyreHeros"):
            self.assertTrue(ownfont.is_sans(name), name)
        for name in ("TimesLTStd", "MinionPro", "TimesNewRoman", "TeXGyrePagellaX", ""):
            self.assertFalse(ownfont.is_sans(name), name)

    def test_a_line_takes_its_majority_family_by_glyph_count_and_only_the_family(self):
        """outside lib:908b2d15d647 p28: the page's largest group is a figure's CIDFont+F1 (its own program, inkown,
        \\rmdefault), and the CMR8 caption under it was set in that program (50 face findings). A line's box holding
        glyphs of two families is set in the one with more glyphs; nothing but the family comes from the page"""
        own = {"F1": "inkown", "O104b34-Regular": "inkown"}
        caption = ["CMR8"] * 50 + ["F1"] * 3           # a caption's box over three figure glyphs
        label = ["F1"] * 30 + ["CMR8"] * 2
        self.assertEqual(judge.own_line_family(caption, None, own, None), ("cmr", None), "the caption: CM, named")
        self.assertEqual(judge.own_line_family(label, None, own, None), (None, "inkown"), "the label: the page's own")
        # a page whose own programs are a further family only (\\rmdefault untouched): the page's family stays the
        # default, as before
        self.assertEqual(judge.own_line_family(caption, None, {"FormataOTF-Reg": "inkown2"}, None), (None, None))
        self.assertEqual(judge.own_line_family(caption, None, {}, "ptm"), ("ptm", None), "no own programs: as given")
        self.assertEqual(judge.own_line_family(["CMR8"] * 3 + ["F1"] * 2, None, own, "ptm"), ("ptm", None),
                         "line_family's own answer stands")
        # the family alone: the text set is the reading's, whatever the page's glyphs in the box say
        sig = inspect.signature(judge.own_line_family)
        self.assertEqual(list(sig.parameters), ["fonts", "letters", "own_fams", "lf"], "no text, no size")

    def test_the_traces_glyph_ids_name_their_characters(self):
        t = ('<page number="1"><span font="EAAAAF+ArialUnicodeMS"><g unicode="(" glyph="5" x="0"/>'
             '<g unicode="1" glyph="6" x="3"/><g unicode="1" glyph="6" x="9"/><g unicode="&amp;" glyph="7" x="1"/>'
             '<g unicode="a" glyph="8" x="1"/><g unicode="b" glyph="8" x="2"/><g unicode="fi" glyph="9" x="2"/>'
             '</span></page><page number="2"><span font="EAAAAF+ArialUnicodeMS"><g unicode="z" glyph="10" x="0"/>')
        g = judge.trace_gids(t, 1)
        self.assertEqual(g["EAAAAF+ArialUnicodeMS"], {5: 0x28, 6: 0x31, 7: 0x26},
                         "two readings of one id (8) and a ligature (9) name nothing; page 2 is another page")
        self.assertEqual(g["ArialUnicodeMS"], g["EAAAAF+ArialUnicodeMS"], "the name without its subset tag too")
        self.assertEqual(judge.trace_gids(t, 2)["ArialUnicodeMS"], {10: 0x7A})
        # two subsets of one face number their glyphs each their own way: the bare name is neither's
        two = ('<page number="1"><span font="GEAJXH+CharisSIL"><g unicode="t" glyph="2" x="0"/></span>'
               '<span font="QFHAQS+CharisSIL"><g unicode="S" glyph="2" x="0"/></span></page>')
        g2 = judge.trace_gids(two, 1)
        self.assertEqual((g2["GEAJXH+CharisSIL"], g2["QFHAQS+CharisSIL"]), ({2: 0x74}, {2: 0x53}))
        self.assertNotIn("CharisSIL", g2)


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class NegativePage(unittest.TestCase):
    """a page printed light on dark (board Uebung12 p2, a slide: white text and fraction bar on black): its render
    is inverted before ink is read, so its fraction bar is a page rule and the reading's right bar is not invented"""
    LINE = "$a=\\frac{1}{\\det A}$"
    READ = "\\(a=\\frac{1}{\\det A}\\)"

    def test_the_bar_of_a_negative_page_is_found(self):
        with tempfile.TemporaryDirectory(prefix="test-negative-") as d:
            pos, _ = _accent_case(d, "pos", self.LINE, self.READ, preamble="\\usepackage{xcolor}\n")
            neg, out = _accent_case(d, "neg", self.LINE, self.READ,
                                    preamble="\\usepackage{xcolor}\\pagecolor{black}\\color{white}\n")
            self.assertEqual((pos["rules_a"], pos["rules_invented"]), (1, 0), "the fixture: one bar, found")
            self.assertEqual((neg["rules_a"], neg["rules_invented"], neg["rules_missing"]), (1, 0, 0),
                             [l for l in out if l.startswith("R ")])
            self.assertEqual(neg["glyph"], pos["glyph"], "and its glyphs read as on the light page")

    def test_dark_half_both_sides(self):
        self.assertFalse(judge.dark_half(bytes([255, 255, 255, 0])))
        self.assertTrue(judge.dark_half(bytes([0, 0, 0, 255])))


class RightByText(unittest.TestCase):

    def test_line_verdicts(self):
        out = ("G L0 a a 1 0 0 0 0 - - F 1 2 3 4 0.000 -\n"
               "G L1 ( ( 1 90 20 40 1 xi - RMTMI 1 2 3 4 0.000 s\nE L1 ( delimiter\n"
               "G L2 g g 1 37 10 32 1 i xi LinLibertineI 1 2 3 4 0.000 s\nE L2 g maths_text\n"
               "G L2 x y 0 90 20 40 1 - - F 1 2 3 4 0.000 g\n"
               "G L3 ( ( 1 90 20 40 1 xi - RMTMI 1 2 3 4 0.000 s\nE L3 ( delimiter\nU L3 A x 1 2 3 4\n"
               "JUDGE1 glyph 1\n")
        self.assertEqual(judge.line_verdicts(out), {1: "text", 2: "ink", 3: "ink"},
                         "L0 exact; L1 right by text; L2 another character; L3 an unpaired glyph")
        self.assertEqual(judge.line_verdicts("K L4 missing 1 2 3 4\n" + out)[4], "ink", "a stroke alone")

    """findings on a reading right by text, not by ink (coordinator, 2026-12-06): a delimiter's face, maths italic
    against text italic. The G line and the glyph/style counts stay; an E line marks them (eqlists final-clean: 357
    of 402 style findings)"""

    def test_delimiters(self):
        self.assertEqual(judge.excused("(", "(", "xi", "-", "RMTMI", "s"), "delimiter", "MathTime's ( against CM's")
        self.assertEqual(judge.excused("(", "(", "-", "x", "CMR10", "s"), "delimiter", "only the maths mark")
        self.assertEqual(judge.excused(")", ")", "-", "-", "MTEX", "g"), "delimiter", "a MathTime page font: no copy")
        self.assertIsNone(judge.excused("(", "(", "b", "-", "CMBX10", "s"), "bold lost is the reading's")
        self.assertIsNone(judge.excused("(", "(", "-", "-", "CMR10", "g"), "same face, other ink: a glyph finding")

    def test_maths_and_text_italic(self):
        self.assertEqual(judge.excused("X", "X", "i", "xi", "URWPalladioL-Ital", "s"), "maths_text")
        self.assertEqual(judge.excused("&#x3c1;", "&#x3c1;", "xi", "i", "CMMI10", "s"), "maths_text")
        self.assertIsNone(judge.excused("x", "x", "xi", "x", "CMMI10", "s"), "upright for italic is the reading's")
        self.assertIsNone(judge.excused("x", "x", "xi", "xbi", "CMMI10", "s"), "bold too")

    def test_never_another_character_nor_no_finding(self):
        self.assertIsNone(judge.excused("(", "[", "xi", "-", "RMTMI", "s"))
        self.assertIsNone(judge.excused("(", "(", "xi", "-", "RMTMI", "-"))


class OneCharacter(unittest.TestCase):
    """judge.one_character: what "the text agrees" means wherever it is counted (glyphdrill3-66's census, the
    coordinator's ruling of 2026-12-06)"""

    def test_spellings_are_one_character(self):
        for a, b in (("&#xb5;", "&#x3bc;"), ("&#x2126;", "&#x3a9;"), ("&#x394;", "&#x2206;"), ("&#x22c5;", "&#xb7;"),
                     ("*", "&#x2217;"), ("&#x2019;", "&#x2032;")):
            self.assertTrue(judge.one_character(a, b), (a, b))
            self.assertEqual(judge.aligned(a), judge.aligned(b), "and one key to the alignment")

    def test_variants_only_for_the_text(self):
        for a, b in (("&#x3c6;", "&#x3d5;"), ("&#x3b5;", "&#x3f5;")):
            self.assertTrue(judge.one_character(a, b), (a, b))
            self.assertNotEqual(judge.aligned(a), judge.aligned(b), "\\phi against \\varphi: the ink decides")

    def test_maths_alphanumerics_are_their_letter(self):
        self.assertTrue(judge.one_character("&#x1d45a;", "m"))
        self.assertTrue(judge.one_character("&#x1d43b;", "H"))
        self.assertFalse(judge.one_character("&#x1d45a;", "n"))

    def test_the_glyph_name_of_a_tex_font_names_the_letter(self):
        # lib:8fb4c29480b2 p4: CMMI12 code 18 "theta", ToUnicode omega; code 14 "delta", ToUnicode partial
        self.assertEqual(judge.page_character("&#x3c9;", "theta", "ATJHMN+CMMI12"), "&#x3b8;")
        self.assertEqual(judge.page_character("&#x3c9;", "theta", "BgfcvfQdrswkNxkjlxQrmvwlBgyydnCMMI12"), "&#x3b8;")
        self.assertEqual(judge.page_character("&#x3c9;", "theta", "Times-Italic"), "&#x3c9;", "not a TeX font")
        self.assertEqual(judge.page_character("&#x2202;", "delta", "CMMI12"), "&#x3b4;", "lib:8fb4 code 14")
        self.assertEqual(judge.page_character("(", "delta", "CMMI12"), "(", "other symbols stay the ToUnicode's")
        for name in ("ff", "fi", "fl", "ffi", "ffl"):
            self.assertEqual(judge.page_character("f", name, "CMR10"), "f", "a ligature's name is no letter: " + name)
        self.assertEqual(judge.page_character("a", "", "CMMI12"), "a", "no name: the ToUnicode's")
        self.assertEqual(judge.page_character("&#x3b8;", "theta", "CMMI12"), "&#x3b8;")

    #: every pair `one_drawing` lets pass, by hand: a pair added to the lists without a line here fails the test below
    DRAWINGS = ("\u00b5\u03bc \u2126\u03a9 \u0394\u2206 \u00b0\u2218 \u00b0\u25e6 \u2218\u25e6 *\u2217 |\u2223 ~\u223c ~\u02dc \u223c\u02dc \u00b7\u22c5 \u00b7\u2219 \u22c5\u2219 "
                "\u2225\u2016 -\u2010 -\u2011 \u2010\u2011 \"\u201c \"\u201d \"\u2033 \u201c\u201d \u201c\u2033 \u201d\u2033 '\u2019 '\u2018 '` '\u00b4 '\u2032 "
                "\u2019\u2018 \u2019` \u2019\u00b4 \u2019\u2032 \u2018` \u2018\u00b4 \u2018\u2032 `\u00b4 `\u2032 \u00b4\u2032 "
                "a\u0430 c\u0441 e\u0435 o\u043e p\u0440 x\u0445 y\u0443").split()

    def test_one_drawing_pair_by_pair(self):
        ent = lambda c: c if ord(c) < 128 else "&#x%x;" % ord(c)
        for a, b in self.DRAWINGS:
            for x, y in ((a, b), (b, a)):
                self.assertTrue(judge.one_drawing(ent(x), ent(y)), (x, y))
                self.assertEqual(judge.finding(ent(x), ent(y), "-", "-", 1), "", (x, y))
                self.assertEqual(judge.finding(ent(x), ent(y), "-", "-", 0), "glyph", "a face TeX has: the ink decides")
        listed = {frozenset(p) for s in judge.SPELLINGS + judge.SAME_DRAWING for p in itertools.combinations(sorted(s), 2)}
        passed = {p for p in listed if judge.one_drawing(*map(ent, sorted(p)))}
        self.assertEqual(passed, {frozenset(p) for p in self.DRAWINGS}, "a pair without a line above")
        for a, b in ("-\u2013", "-\u2212", "\u2013\u2014", "\u03c6\u03d5", "\u03b5\u03f5", "58", "gq", "FE", "([", "+\u00b1", "lI", "o0", "\u0442m"):
            self.assertFalse(judge.one_drawing(ent(a), ent(b)), (a, b))
            self.assertEqual(judge.finding(ent(a), ent(b), "-", "-", 1), "undecided", (a, b))

    def test_other_letters_differ(self):
        for a, b in (("a", "b"), ("&#x3c9;", "&#x3b8;"), ("&#x2202;", "&#x3b4;"), ("l", "1")):
            self.assertFalse(judge.one_character(a, b), (a, b))


class CMSansPage(unittest.TestCase):
    """a CM page whose text is mostly CM's sans sets plain text in sans (`CM_SANS_DEFAULT`): held-out lib:768c5289d419
    p4, LMSans12 throughout, MathPix's plain text set in LM Roman, 958 glyph findings of the same character"""
    LINE = "Die Annahme gilt, und wir finden Arbeit und Wurzel hier wieder, Seite um Seite."

    def test_plain_text_on_a_sans_page_is_sans(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-cmsans-") as d:
            res, out = _accent_case(d, "sans", self.LINE, self.LINE, "\\renewcommand{\\familydefault}{\\sfdefault}\n",
                                    route="glyph", setter=False)
            self.assertEqual(res["glyph"], 0, [ln for ln in out if ln.startswith("G ") and ln.split()[-1] == "g"])
            pre = judge.font_preamble(os.path.join(d, "sans", "page.pdf"), 1)
            self.assertEqual(pre[0], "cm")
            self.assertIn(judge.CM_SANS_DEFAULT, pre[1])
            # a reading that sets it in roman stays a finding
            res, out = _accent_case(d, "rm", self.LINE, "\\textrm{" + self.LINE + "}",
                                    "\\renewcommand{\\familydefault}{\\sfdefault}\n", route="glyph", setter=False)
            self.assertGreaterEqual(res["glyph"] + res["style"], 10)

    def test_not_on_a_serif_page_with_a_sans_heading(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-cmsans-") as d:
            _accent_case(d, "rm", "\\textsf{Heading} " + self.LINE, "\\textsf{Heading} " + self.LINE, route="glyph",
                         setter=False)
            pre = judge.font_preamble(os.path.join(d, "rm", "page.pdf"), 1)
            self.assertEqual(pre[0], "cm")
            self.assertNotIn(judge.CM_SANS_DEFAULT, pre[1])
            fonts = subprocess.run(["pdffonts", os.path.join(d, "rm", "page.pdf")], capture_output=True, text=True).stdout
            self.assertIn("CMSS10", fonts, "the fixture holds a sans heading")
            # a Times page with a CMSS heading: its family is no CM, and its text stays roman
            _accent_case(d, "ptm", "\\textsf{Heading} " + self.LINE, self.LINE, "\\renewcommand{\\rmdefault}{ptm}\n",
                         route="glyph", setter=False)
            pre = judge.font_preamble(os.path.join(d, "ptm", "page.pdf"), 1)
            self.assertEqual(pre[0], "times")
            self.assertNotIn(judge.CM_SANS_DEFAULT, pre[1])


class BoardStyleFaults(unittest.TestCase):
    """three faces the judge set or read wrong on board pages (pdfdrill-85's census, coordinator 2026-12-17)"""
    SCALED = "{\\fontsize{10.95}{13.6}\\selectfont This is [\\textbf{SGA3}, XXIII, 2.3] and \\textit{further} text here.}"
    BOLD = "Let $\\boldsymbol{p}$ and $p$ be points, with $x + y = 2$ and \\textit{fields} of $f(x)$ here."
    PTMX = ("\\usepackage{times}\\usepackage{mathptmx}\\DeclareFontFamily{OML}{bm}{\\skewchar\\font=127}"
            "\\DeclareFontShape{OML}{bm}{b}{it}{<-> ntxbmi}{}\\SetSymbolFont{letters}{bold}{OML}{bm}{b}{it}"
            "\\usepackage{amsmath}\n")

    def test_bold_in_a_scaled_cm_line_stays_bold(self):
        """board lib:b21e554b9232 p201: \\\\textbf{SGA3} in a CMR10 line at 10.95 pt, set in `scaled_preamble`'s family,
        whose m/n alone was declared: set regular, 4 style findings in ours"""
        with tempfile.TemporaryDirectory(prefix="test-judge-scaled-") as d:
            res, out = _accent_case(d, "sc", self.SCALED, self.SCALED.split("\\selectfont ")[1][:-1], route="glyph",
                                    setter=False)
            tex = open(os.path.join(d, "sc", "w", "lines.tex")).read()
            self.assertIn("inkscaledcmr10", tex, "the line is set in the scaled design")
            styled = [ln.split() for ln in out if ln.startswith("G ") and ln.split()[-1] in ("s", "g")]
            self.assertEqual(styled, [])
            self.assertIn("{bx}{n}{<-> cmbx10}", judge.scaled_preamble({"cmr10"}))
            self.assertIn("{bx}{n}{<-> ssub * cmss/bx/n}", judge.scaled_preamble({"cmss17"}), "no cmssbx17: LaTeX's")

    def test_boldsymbol_under_mathptmx_is_bold_maths_italic(self):
        """board lib:c57ac038ae5f p293: \\\\boldsymbol{p} under mathptmx fell to Times-Italic, 69 style findings in
        every column, where the page draws MathTime's bold maths italic"""
        with tempfile.TemporaryDirectory(prefix="test-judge-bmi-") as d:
            res, out = _accent_case(d, "bmi", self.BOLD, self.BOLD, self.PTMX, route="glyph", setter=False)
            pre = judge.font_preamble(os.path.join(d, "bmi", "page.pdf"), 1)[1]
            self.assertIn(judge.MATHPTMX, pre)
            self.assertIn(judge.BOLD_MATHS_ITALIC, pre)
            bold = [ln.split() for ln in out if ln.startswith("G ") and "NewTXBMI" in ln.split()[11]]
            self.assertEqual([g[2] for g in bold], ["p"], out)
            self.assertEqual([g for g in bold if g[-1] != "-"], [])
            res, out = _accent_case(d, "plain", self.BOLD, self.BOLD.replace("\\boldsymbol{p}", "p"), self.PTMX,
                                    route="glyph", setter=False)
            kinds = [ln.split()[-1] for ln in out if ln.startswith("G ") and "NewTXBMI" in ln.split()[11]]
            self.assertEqual(len(kinds), 1)
            self.assertIn(kinds[0], ("s", "g"), "a lost bold stays a finding")
            plain = judge.font_preamble(os.path.join(d, "plain", "page.pdf"), 1)[1]
            _accent_case(d, "nob", "Let $p$ be a point, with $x + y = 2$ and \\textit{fields} of $f(x)$ here.",
                         "Let $p$ be a point.", "\\usepackage{times}\\usepackage{mathptmx}\n", route="glyph",
                         setter=False)
            self.assertNotIn(judge.BOLD_MATHS_ITALIC, judge.font_preamble(os.path.join(d, "nob", "page.pdf"), 1)[1],
                             "only where the page draws bold maths italic")
            self.assertIn(judge.BOLD_MATHS_ITALIC, plain)

    def test_boldsymbol_where_the_page_prints_it_in_times_bold_italic(self):
        """pdfdrill-85 via the coordinator (2026-12-21): a page whose bold maths letter is Times-BoldItalic, the TEXT
        face (style "bi", not "xbi"). BOLD_MATHS_ITALIC was not declared, \\boldsymbol{r} fell to Times-Italic, a false
        bi>i style finding"""
        page = "Let $\\text{\\textbf{\\textit{r}}}$ and $r$ be points, with $x + y = 2$ and \\textit{fields} of $f(x)$ here."
        read = "Let $\\boldsymbol{r}$ and $r$ be points, with $x + y = 2$ and \\textit{fields} of $f(x)$ here."
        pre_page = "\\usepackage{times}\\usepackage{mathptmx}\\usepackage{amsmath}\n"
        with tempfile.TemporaryDirectory(prefix="test-judge-tbi-") as d:
            res, out = _accent_case(d, "tbi", page, read, pre_page, route="glyph", setter=False)
            pre = judge.font_preamble(os.path.join(d, "tbi", "page.pdf"), 1)[1]
            self.assertIn(judge.BOLD_MATHS_ITALIC, pre)
            r = [ln.split() for ln in out if ln.startswith("G ") and ln.split()[2] == "r" and ln.split()[9] == "bi"]
            self.assertEqual(len(r), 1, out)
            self.assertEqual(r[0][-1], "-", r)
            res, out = _accent_case(d, "lost", page, read.replace("\\boldsymbol{r}", "r"), pre_page, route="glyph",
                                    setter=False)
            r = [ln.split() for ln in out if ln.startswith("G ") and ln.split()[2] == "r" and ln.split()[9] == "bi"]
            self.assertEqual(len(r), 1)
            self.assertIn(r[0][-1], ("s", "g"), "a lost bold stays a finding")

    def test_the_faces_by_name(self):
        self.assertEqual(judge.style("FkbwrdBLEX"), "x", "MathTime's big extension (lib:3fe71b4ef018 p328)")
        self.assertEqual(judge.style("BLEX"), "x")
        self.assertEqual(judge.style("Blexx"), "")
        self.assertTrue(re.search(judge.MATHTIME, "FkbwrdBLEX"), "a MathTime face: its delimiters are excused")
        self.assertEqual(judge.excused("[", "[", "x", "x", "FkbwrdBLEX", "g"), "delimiter")
        # and a face TeX cannot set: Belleek has no metrics, so its ink against the stand-in's says nothing (board
        # lib:3fe71b4ef018 p328: 7 such glyph findings cost 2 of its 5 formulas in board state 182)
        self.assertTrue(judge.unsettable("FkbwrdBLEX"))
        self.assertTrue(judge.unsettable("ABCDEF+BLEX"))
        self.assertFalse(judge.unsettable("CMEX10"))
        self.assertEqual(subprocess.run(["kpsewhich", "blex.tfm"], capture_output=True, text=True).stdout, "",
                         "if TeX gains Belleek's metrics, set it instead")
        self.assertEqual(judge.style("ABCDEF+NewTXBMI"), "xbi")
        self.assertEqual(judge.style("NewTXBMI7"), "xbi")
        self.assertEqual(judge.style("NewTXMI"), "", "newtx's regular maths italic as before")
class TypewriterAtItsOwnSize(unittest.TestCase):
    """a line's \\texttt the page draws smaller than the line's text is set at that measured size (`tt_size`):
    830_paper p7 draws its inline typewriter at 8.97 bp in 9.96 bp text, 31 findings in ours' right \\texttt"""
    PAGE = "Call {\\small\\texttt{make\\_index}} and {\\small\\texttt{run}} to build the index of the archive."
    READ = "Call \\texttt{make\\_index} and \\texttt{run} to build the index of the archive."

    def mono(self, out):
        return [ln.split() for ln in out if ln.startswith("G ") and "m" in ln.split()[9]]

    def test_a_smaller_typewriter_is_set_at_its_size(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-tt-") as d:
            res, out = _accent_case(d, "small", self.PAGE, self.READ, route="glyph", setter=False)
            tex = open(os.path.join(d, "small", "w", "lines.tex")).read()
            self.assertRegex(tex, r"\\inkttat\{9\.0\d*\}")
            self.assertEqual(len(self.mono(out)), 12, out)
            self.assertEqual([g for g in self.mono(out) if g[-1] != "-"], [])

    def test_a_typewriter_at_the_text_size_is_unchanged(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-tt-") as d:
            page = self.PAGE.replace("{\\small", "{").replace("}} ", "} ")
            res, out = _accent_case(d, "same", self.READ, self.READ, route="glyph", setter=False)
            tex = open(os.path.join(d, "same", "w", "lines.tex")).read()
            self.assertNotIn("inkttold", tex)
            self.assertEqual([g for g in self.mono(out) if g[-1] != "-"], [])

    def test_the_size_is_the_lines_own(self):
        c = lambda font, size: ("a", 0, 100, 0, 0, 1, 1, font, size)
        text = [c("CMR10", 9.96)] * 6
        self.assertEqual(judge.tt_size(text, 9.96), None, "no typewriter")
        self.assertEqual(judge.tt_size([c("CMTT10", 7.97)] * 4, 7.97), None, "a code line is its own size")
        self.assertEqual(judge.tt_size(text + [c("CMTT10", 10.0)] * 3, 9.96), None, "within TeX's 1%")
        self.assertEqual(judge.tt_size(text + [c("CMTT9", 8.97)] * 3, 9.96), judge.set_size(8.97))
        self.assertEqual(judge.tt_size(text + [c("CMTT9", 8.97)] * 3 + [c("CMMI10", 7.0)] * 5, 9.96),
                         judge.set_size(8.97), "maths does not vote")


class TopFiveJudgeFaults(unittest.TestCase):
    """three judge faults on ours' most-flagged pages of board state 181 (coordinator 2026-12-17): narrow Courier,
    a figure label's text in its scaled design, an exercise number in the page's own bold face"""

    def test_narrow_courier_sets_texttt_narrow(self):
        """held-out atc24-zhong p4: its code in NimbusMonL-Regu-Extend_850, pdftex's Courier at 85% width (pslatex's
        pcrr8tn); set in full Courier, 55 glyph findings in ours' right \\\\texttt"""
        page = "The tool runs \\texttt{cache-coherent} checks on every \\texttt{DMsystem} in the cluster today."
        pre = ("\\usepackage{times}\\DeclareFontFamily{T1}{pcrn}{\\hyphenchar\\font=-1}"
               "\\DeclareFontShape{T1}{pcrn}{m}{n}{<-> pcrr8tn}{}\\DeclareFontFamily{OT1}{pcrn}{\\hyphenchar\\font=-1}"
               "\\DeclareFontShape{OT1}{pcrn}{m}{n}{<-> pcrr7tn}{}\\renewcommand{\\ttdefault}{pcrn}\n")
        with tempfile.TemporaryDirectory(prefix="test-judge-pcrn-") as d:
            res, out = _accent_case(d, "n", page, page, pre, route="glyph", setter=False)
            names = {c[7].split("+")[-1] for c in judge.chars(os.path.join(d, "n", "page.pdf"), 1, 1)[0]}
            self.assertIn("NimbusMonL-Regu-Extend_850", names)
            self.assertIn(judge.NARROW_COURIER, judge.font_preamble(os.path.join(d, "n", "page.pdf"), 1)[1])
            mono = [ln.split() for ln in out if ln.startswith("G ") and "Extend" in ln.split()[11]]
            self.assertEqual(len(mono), 22, out)
            self.assertEqual([g for g in mono if g[-1] != "-"], [])
            # full-width Courier on a page is not narrowed
            res, out = _accent_case(d, "w", page, page, "\\usepackage{times}\n", route="glyph", setter=False)
            self.assertNotIn(judge.NARROW_COURIER, judge.font_preamble(os.path.join(d, "w", "page.pdf"), 1)[1])

    def test_a_figure_labels_text_is_in_its_scaled_design(self):
        """held-out lib:5eaca668d00e p12: a figure label \\\\textsf{GW with} $\\\\mathcal{I} = 10^{0}$ in CMSS12 at
        6.2 pt; its inline maths kept it out of `cm_scaled`, and its text was set in cmss8, 20 glyph findings"""
        page = ("{\\fontencoding{OT1}\\fontfamily{figss}\\fontsize{6.2}{7.4}\\selectfont GW with $\\mathcal{I} = 10^{0}$"
                " and GW with $\\mathcal{I} = 10^{3}$ shown}")
        read = "\\textsf{GW with} $\\mathcal{I} = 10^{0}$ and \\textsf{GW with} $\\mathcal{I} = 10^{3}$ \\textsf{shown}"
        pre = "\\DeclareFontFamily{OT1}{figss}{}\\DeclareFontShape{OT1}{figss}{m}{n}{<-> cmss12}{}\n"
        with tempfile.TemporaryDirectory(prefix="test-judge-figss-") as d:
            res, out = _accent_case(d, "f", page, read, pre, route="glyph", setter=False)
            tex = open(os.path.join(d, "f", "w", "lines.tex")).read()
            self.assertIn("inkscaledcmss12", tex)
            sans = [ln.split() for ln in out if ln.startswith("G ") and ln.split()[11].endswith("CMSS12")]
            self.assertGreaterEqual(len(sans), 20, out)
            self.assertEqual([g for g in sans if g[-1] != "-"], [])
            # a formula line's bold digits are its maths': not its text's design (board 1511.08771 p2709, 121 style
            # findings when the line took CMBX10 and set its parentheses bold)
            page = ("{\\fontsize{10.95}{13.6}\\selectfont (\\textbf{27027}) $\\oplus(\\mathbf{19683})\\oplus"
                    "(\\mathbf{10395})\\oplus(\\mathbf{3375})\\oplus(\\mathbf{10296})$ and so on}")
            read = ("(\\textbf{27027}) $\\oplus(\\mathbf{19683})\\oplus(\\mathbf{10395})\\oplus(\\mathbf{3375})"
                    "\\oplus(\\mathbf{10296})$ and so on")
            res, out = _accent_case(d, "bf", page, read, route="glyph", setter=False)
            self.assertNotIn("inkscaledcmbx10", open(os.path.join(d, "bf", "w", "lines.tex")).read())
            self.assertEqual([ln for ln in out if ln.startswith("G ") and ln.split()[-1] == "s"], [])


class OwnBoldAtLineHead(unittest.TestCase):
    """a line's first \\textbf in the page's own bold face where the line is set in TeX's family (`own_bold`):
    held-out lib:5fd87021b5be p166, exercise numbers \\textbf{6.7.} in LinotypeAperto-SemiBold at the head of CM
    lines, 26 glyph findings in ours. The fixture: Bera Sans Bold renamed InkNumSans-Bold"""
    BODY = "We measured the time each reader took to finish a page."
    LINES = (("{\\num 6.7.} If the operation is addition, and any set of", "\\textbf{6.7.} If the operation is addition, and any set of"),
             ("{\\num 6.8.} In {\\bf U}(8), every element is its own inverse", "\\textbf{6.8.} In \\textbf{U}(8), every element is its own inverse"),
             ("{\\num 6.6.} {\\bf a 1 2 3 4 5 6 7 8 9}", "\\textbf{6.6. a 1 2 3 4 5 6 7 8 9}"),
             ("{\\bf Q} is then {\\num 6.12.} and the rest", "\\textbf{Q} is then \\textbf{6.12.} and the rest"))

    @classmethod
    def setUpClass(cls):
        src = subprocess.run(["kpsewhich", "fvsb8a.pfb"], capture_output=True, text=True).stdout.strip()
        if not src:
            raise unittest.SkipTest("needs Bera Sans Bold (fvsb8a.pfb)")
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-own-bold-")
        d = cls.tmp.name
        subprocess.run(["fontforge", "-lang=ff", "-c", 'Open($1); SetFontNames("InkNumSans-Bold", "InkNumSans", '
                        '"InkNumSans Bold"); Generate("inknum.pfb")', src], cwd=d, capture_output=True, check=True)
        subprocess.run(["afm2tfm", "inknum.afm", "inknum.tfm"], cwd=d, capture_output=True, check=True)
        body = "".join("\\par\\noindent " + p for p, _ in cls.LINES)
        with open(os.path.join(d, "page.tex"), "w") as fh:
            fh.write("\\documentclass[10pt]{article}\\pagestyle{empty}\\pdfmapline{+inknum InkNumSans-Bold <inknum.pfb}"
                     "\\font\\num=inknum at 10pt \\begin{document}\\noindent " + cls.BODY + body
                     + "\\par\\noindent " + cls.BODY + "\\end{document}\n")
        subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                       capture_output=True, check=True)
        cls.pdf = os.path.join(d, "page.pdf")
        x = subprocess.run(["pdftotext", "-bbox-layout", cls.pdf, "-"], capture_output=True, text=True, check=True).stdout
        cls.boxes = [tuple(float(v) for v in m) for m in LINE_BOX.findall(x)]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    run_judge = OwnFaceBesideTeXFamily.run_judge

    def test_the_numbers_are_set_in_the_pages_bold(self):
        self.assertEqual(len(self.boxes), 6)
        res, out = self.run_judge("r", [self.BODY] + [r for _, r in self.LINES] + [self.BODY])
        out = out.splitlines()
        own = [ln.split() for ln in out if ln.startswith("G ") and ln.split()[11].endswith("InkNumSans-Bold")]
        self.assertEqual(len(own), 17, out)
        self.assertEqual([(g[1], g[2]) for g in own if g[-1] != "-" and g[1] not in ("L3", "L4")], [],
                         "6.7. and 6.8. in the page's own bold")
        tex = open(os.path.join(self.tmp.name, "r", "w", "lines.tex")).read()
        self.assertEqual(tex.count("\\inkownbf{"), 2, "not the table head, whose bold is mostly CMBX10")
        cm = [ln.split() for ln in out if ln.startswith("G ") and ln.split()[11].endswith("CMBX10")]
        self.assertEqual([(g[1], g[2]) for g in cm if g[-1] != "-"], [], "U and the table head stay in CMBX")
        self.assertTrue({("L2", "U"), ("L4", "Q")} <= {(g[1], g[2]) for g in cm}, "paired, in CMBX: only the first")


    def test_in_maths_the_first_textbf_stays_latexs(self):
        """eqlists arxiv.2310.03024v2 p5, t-4fd0c73a8f33df7d: a display's \\textbf{x} under \\inkownbf was set by
        \\selectfont in maths mode, a maths italic x, not bold: 6 T1 records inexact on 62d559f"""
        with tempfile.TemporaryDirectory(prefix="test-judge-own-bold-maths-") as d:
            with open(os.path.join(d, "p.tex"), "w") as fh:
                fh.write("\\documentclass{article}\\usepackage[T1]{fontenc}\\pagestyle{empty}" + judge.OWN_BF_PRE
                         + "\\begin{document}\\inkownbf{pag}$\\textbf{x}^2$ \\textbf{y}\\par"
                         "\\inkownbf{pag}\\textbf{z}\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "p.tex"], cwd=d,
                           capture_output=True, check=True)
            got = {c[0]: c[7].split("+")[-1] for c in judge.chars(os.path.join(d, "p.pdf"), 1, 1)[0]}
        self.assertTrue(got["x"].startswith(("SFBX", "EC")), got)      # LaTeX's bold, cm-super
        self.assertEqual(got["y"], got["x"], "the one shot is spent in maths")
        self.assertIn("URWGothic", got["z"], "in text: the family given (pag)")


class SharedTrueTypeProgram(unittest.TestCase):
    """two subsets of one face sharing one FontFile2 (held-out lib:6e29eb223a57 p8, BCDEEE+ and
    BCDFEE+TimesNewRomanPS-BoldMT): each name has its program, or the second's glyphs are scored against the page's
    rendered ink (51 glyph findings of the same character in ours)"""

    def test_each_name_gets_the_shared_program(self):
        ttf = subprocess.run(["kpsewhich", "DejaVuSans.ttf"], capture_output=True, text=True).stdout.strip()
        if not ttf:
            self.skipTest("no DejaVuSans.ttf")
        with open(ttf, "rb") as fh:
            prog = fh.read()
        objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
                b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 100] /Contents 4 0 R"
                b" /Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> >>",
                None,
                b"<< /Type /Font /Subtype /TrueType /BaseFont /AAAAAA+DejaVuSans /FirstChar 97 /LastChar 98"
                b" /Widths [613 635] /FontDescriptor 7 0 R >>",
                b"<< /Type /Font /Subtype /TrueType /BaseFont /BBBBBB+DejaVuSans /FirstChar 97 /LastChar 98"
                b" /Widths [613 635] /FontDescriptor 8 0 R >>",
                b"<< /Type /FontDescriptor /FontName /AAAAAA+DejaVuSans /Flags 32 /FontBBox [0 0 1000 1000]"
                b" /ItalicAngle 0 /Ascent 900 /Descent -200 /CapHeight 700 /StemV 80 /FontFile2 9 0 R >>",
                b"<< /Type /FontDescriptor /FontName /BBBBBB+DejaVuSans /Flags 32 /FontBBox [0 0 1000 1000]"
                b" /ItalicAngle 0 /Ascent 900 /Descent -200 /CapHeight 700 /StemV 80 /FontFile2 9 0 R >>",
                None]
        content = b"BT /F1 12 Tf 10 50 Td (ab) Tj /F2 12 Tf 30 0 Td (ab) Tj ET"
        out, offs = bytearray(b"%PDF-1.4\n"), []
        for k, o in enumerate(objs, 1):
            offs.append(len(out))
            if k == 4:
                o = b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream"
            elif k == 9:
                o = b"<< /Length %d /Length1 %d >>\nstream\n" % (len(prog), len(prog)) + prog + b"\nendstream"
            out += b"%d 0 obj\n" % k + o + b"\nendobj\n"
        xref = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
        out += b"".join(b"%010d 00000 n \n" % o for o in offs)
        out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
        with tempfile.TemporaryDirectory(prefix="test-judge-shared-tt-") as d:
            pdf = os.path.join(d, "p.pdf")
            with open(pdf, "wb") as fh:
                fh.write(out)
            fd = os.path.join(d, "fonts")
            judge.textpos.origins(pdf, 1, 1, d, fontdir=fd)
            names = sorted(re.sub(r"^font-\d+-", "", f) for f in os.listdir(fd) if f.endswith(".ttf"))
            self.assertEqual(names, ["AAAAAA+DejaVuSans.ttf", "BBBBBB+DejaVuSans.ttf"])
            fonts = judge.Fonts(pdf, fd, extract=False, truetype=True)
            self.assertEqual(sorted(fonts.tt), ["AAAAAA+DejaVuSans", "BBBBBB+DejaVuSans"])


class EllipsisAsItsGlyph(unittest.TestCase):
    """U+2026 is set as an ellipsis, not NFKC's three periods, and in an own face with an ellipsis glyph as that
    glyph (held-out lib:6e29eb223a57 p8's "Erik Watts", two ellipses, "is the son of Bill")"""

    def test_the_ellipsis_is_not_three_periods(self):
        self.assertIn("\\dots", judge.latex_text("Watts …… is"))
        self.assertNotIn("...", judge.latex_text("Watts …… is"))
        self.assertEqual(judge.latex_text("％"), "\\%", "a full-width percent still goes through NFKC")

    def test_an_own_face_with_an_ellipsis_draws_it(self):
        ttf = subprocess.run(["kpsewhich", "DejaVuSans.ttf"], capture_output=True, text=True).stdout.strip()
        if not ttf or not judge.ownfont.available():
            self.skipTest("no DejaVuSans.ttf or no fontforge")
        with tempfile.TemporaryDirectory(prefix="test-judge-ellipsis-") as d:
            tag = judge.ownfont.make(ttf, "", False, d, name="InkTestSans")
            self.assertTrue(tag)
            path, name = judge.ownfont.encoding(tag, os.path.dirname(judge.ownfont.TFM[tag]))
            self.assertNotEqual(path, judge.ownfont.enc()[0], "its own encoding")
            with open(path, encoding="latin-1") as fh:
                vec = re.findall(r"/([^\s\[\]/]+)", fh.read().partition("[")[2])
            self.assertEqual(vec[judge.ownfont.ELLIPSIS_SLOT], "ellipsis")
            pl = subprocess.run(["tftopl", judge.ownfont.TFM[tag]], capture_output=True, text=True).stdout
            self.assertRegex(pl, r"\(CHARACTER O 27\s*\n\s*\(CHARWD R (?:0\.[3-9]|1\.0)")
            pre, fams = judge.ownfont.preamble(collections.Counter({"ABCDEF+InkTestSans": 50}), lambda n: ttf,
                                               lambda n: "", "CMMI", True, "cmss", d)
            self.assertIn("\\DeclareTextCommand{\\textellipsis}{T1}", pre)
            self.assertIn("inkell@inkown/m/n", pre)
            # and only there: a face without one keeps LaTeX's three periods
            self.assertNotIn("inkell@inkown/b/n", pre)


class FormulaCensusPageText(unittest.TestCase):
    """a page's text layer that does not name the glyph it draws (glyphdrill4-49's formula census, classes D and E):
    LASY's codes, a slanted Symbol's codes, MathTime's own characters"""

    def test_lasy_codes_are_their_symbols(self):
        """held-out lib:14fad4621f70 p178: a right \\\\Box under a sum, LASY10, read "2" by the page's text layer"""
        with tempfile.TemporaryDirectory(prefix="test-judge-lasy-") as d:
            tex = os.path.join(d, "p.tex")
            with open(tex, "w") as fh:
                fh.write("\\documentclass{article}\\usepackage{latexsym}\\pagestyle{empty}\\begin{document}"
                         "$\\Box\\ \\Diamond\\ \\mho\\ \\leadsto\\ 2$\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "p.tex"], cwd=d,
                           capture_output=True, check=True)
            cs = judge.chars(os.path.join(d, "p.pdf"), 1, 1)[0]
            lasy = [c[0] for c in cs if judge.LASY_FONT.match(c[7].split("+")[-1])]
            self.assertEqual(lasy, ["&#x25a1;", "&#x25c7;", "&#x2127;", "&#x219d;"])
            self.assertIn("2", [c[0] for c in cs if c[7].split("+")[-1].startswith("CMR")], "a 2 in CMR stays 2")

    def test_a_slanted_symbols_codes_are_greek(self):
        """held-out lib:2ffb2566c9f4 p78: Word's SymbolItalic draws theta and phi as q and f in its text layer"""
        body = ('<page id="p1"><font name="ABCDEF+SymbolItalic" size="10">'
                '<char c="q" quad="0 0 5 0 0 10 5 10" x="0" y="10">'
                '<char c="f" quad="5 0 10 0 5 10 10 10" x="5" y="10">'
                '<char c="V" quad="10 0 15 0 10 10 15 10" x="10" y="10">'
                '<font name="ABCDEF+Symbol" size="10"><char c="q" quad="15 0 20 0 15 10 20 10" x="15" y="10">'
                '<font name="ABCDEF+Times-Italic" size="10"><char c="q" quad="20 0 25 0 20 10 25 10" x="20" y="10">'
                '</page>')
        with mock.patch.object(judge, "stext", return_value=body):
            cs = judge.chars("x.pdf", 1, 1)[0]
        self.assertEqual([c[0] for c in cs], ["&#x3b8;", "&#x3c6;", "&#x3c2;", "q", "q"])

    def test_mathtime_glyphs_are_named_by_their_glyph_names(self):
        """held-out lib:8148fa4df052 p3: RMTMI's Gamma1 is U+0174 in the page's text layer, 5 right \\\\Gamma undecided"""
        g = lambda ch, font: (ch, 10.0, 20.0, 0, 0, 1, 1, font, 9.0)
        tr = [("&#x174;", "Gamma1", 10.0, 20.0, "OTFQDW+RMTMI")]
        self.assertEqual(judge.identified([g("&#x174;", "OTFQDW+RMTMI")], tr)[0][0], "&#x393;")
        self.assertEqual(judge.identified([g("&#x174;", "Times-Italic")], tr)[0][0], "&#x174;", "not another face")
        tr = [("a", "a", 10.0, 20.0, "OTFQDW+RMTMI")]
        self.assertEqual(judge.identified([g("a", "OTFQDW+RMTMI")], tr)[0][0], "a", "a name that says nothing")
        # a name that is not a Greek letter's leaves the PDF's character (held-out lib:a9db7ec66ffd p2: MTSYN's
        # U+2227 named as the n-ary and)
        tr = [("&#x2227;", "summation", 10.0, 20.0, "OTFQDW+MTSYN")]
        self.assertEqual(judge.identified([g("&#x2227;", "OTFQDW+MTSYN")], tr)[0][0], "&#x2227;")
        tr = [("&#xfffd;", "summation", 10.0, 20.0, "OTFQDW+MTSYN")]
        self.assertNotEqual(judge.identified([g("&#xfffd;", "OTFQDW+MTSYN")], tr)[0][0], "&#xfffd;", "U+FFFD: any name")

    def test_lasy_is_a_maths_face(self):
        self.assertIn("x", judge.style("LASY10"))
        self.assertIn("x", judge.style("ABCDEF+LASYB10"))
        self.assertNotIn("x", judge.style("LASTRESORT"))


class ScriptscriptAtScriptSize(unittest.TestCase):
    """a page whose scripts of scripts are at the script size: its scriptscript size is its script size
    (`nested_at_script`; held-out lib:b5bb54d3f554 p163, \\tfrac{1}{k^2}'s 2 at 5.98 bp beside its k in 9 pt rows,
    set at LaTeX's 5 and flagged with its fraction rule)"""

    def sizes(self, decl):
        with tempfile.TemporaryDirectory(prefix="test-judge-nested-") as d:
            body = " ".join("$x_{%d} + y_{%d}$ and $\\tfrac{1}{k^{2}}$ then" % (i, i) for i in range(1, 6))
            with open(os.path.join(d, "p.tex"), "w") as fh:
                fh.write("\\documentclass[9pt]{extarticle}\\usepackage{amsmath}" + decl + "\\pagestyle{empty}"
                         "\\begin{document}" + body + "\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "p.tex"], cwd=d,
                           capture_output=True, check=True)
            cs = judge.chars(os.path.join(d, "p.pdf"), 1, 1)[0]
        return cs, judge.math_sizes(cs)

    def test_nested_scripts_at_the_script_size(self):
        cs, got = self.sizes("\\DeclareMathSizes{9}{9}{6}{6}")
        self.assertGreaterEqual(judge.nested_at_script([c for c in cs if c[0].strip()], 5.98), judge.NESTED_AT_SCRIPT)
        self.assertRegex(got, r"\{6\}\{6\}$")

    def test_latexs_own_sizes_stay(self):
        cs, got = self.sizes("")
        self.assertLess(judge.nested_at_script([c for c in cs if c[0].strip()], 5.98), judge.NESTED_AT_SCRIPT)
        self.assertNotRegex(got, r"\{6\}\{6\}$")


class LasyTriangles(unittest.TestCase):
    """on a page whose \\rhd is latexsym's, the judge's is too (`LASY_PRE`; held-out lib:5ff8fa17ee85 p6, 41 \\rhd in
    LASY7 against amsfonts' msam shape)"""

    def face(self, pre):
        with tempfile.TemporaryDirectory(prefix="test-judge-lasy-") as d:
            with open(os.path.join(d, "p.tex"), "w") as fh:
                fh.write("\\documentclass{article}\\usepackage{amsmath,amssymb,amsfonts}" + pre + "\\pagestyle{empty}"
                         "\\begin{document}$a \\rhd b \\lhd c$\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "p.tex"], cwd=d,
                           capture_output=True, check=True)
            cs = judge.chars(os.path.join(d, "p.pdf"), 1, 1)[0]
        return {c[7].split("+")[-1] for c in cs if c[0] not in "abc"}

    def test_lasy_page_sets_lasy(self):
        self.assertEqual(self.face(judge.LASY_PRE), {"LASY10"})

    def test_otherwise_amsfonts(self):
        self.assertEqual(self.face(""), {"MSAM10"})


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class PictureGlyphsBothSides(unittest.TestCase):
    """a reading that draws the page's picture sets the same picture fonts: its copies leave pairing as the page's do
    (eqlists T1 arxiv.2004.05631v1 p70, t-d64c8fcb58f61e65: 12 "U B U+FFFD" under d402747, residual 0 -> 0.0659)"""
    LINE = "so $\\cancel{\\langle F|V\\rangle} + \\cancel{xy}$ here"

    def test_the_readings_copies_are_not_unpaired(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-picture-") as d:
            res, out = _accent_case(d, "pic", self.LINE, self.LINE, "\\usepackage{cancel}\n", route="glyph",
                                    extra_pre="\\usepackage{cancel}")
        self.assertGreater(res["picture_glyphs_a"], 0, "the page draws its lines in LINE10")
        self.assertEqual([x for x in out if x.startswith("U ")], [])
        self.assertEqual((res["unpaired_A"], res["unpaired_B"]), (0, 0))


class GlyphsWithoutUnicode(unittest.TestCase):
    """a page glyph with no Unicode is read by its name (`name_drawn`), or counted as drawing where it draws a picture
    (`picture_glyphs`): state 182's 36 page-side unpaired U+FFFD records"""

    g = staticmethod(lambda ch, x, font: (ch, x, 20.0, 0, 0, 1, 1, font, 9.0))

    def test_tex_names(self):
        self.assertEqual(judge.name_drawn("prime", "CMSY10"), "&#x2032;")
        self.assertEqual(judge.name_drawn("lscript", "CMMI10"), "&#x2113;")
        self.assertEqual(judge.name_drawn("bardbl", "CMSY10"), "&#x2016;")
        self.assertEqual(judge.name_drawn("emptysetAlt2", "pxsys"), "&#x2205;")
        self.assertEqual(judge.name_drawn("summationtext", "CMEX7"), "&#x2211;")
        self.assertEqual(judge.name_drawn("uni2254"), "&#x2254;")
        self.assertEqual(judge.name_drawn("d69", "XYDASH10"), "", "a picture piece's name says nothing")

    def test_mathtime_control_names_are_cmsy_and_cmex_codes(self):
        """board lib:3c16fac66fdd p370: MT2SYT's SI is the list bullet; MT2EXA's NUL cmex's \\bigl("""
        self.assertEqual(judge.name_drawn("SI", "ABCDEF+MT2SYT"), "&#x2022;")
        self.assertEqual(judge.name_drawn("SOH", "MT2SYS"), "&#xb7;")
        self.assertEqual(judge.name_drawn("NUL", "MT2EXA"), "(")
        self.assertEqual(judge.name_drawn("SI", "ABCDEF+SomeFont"), "", "not another font's control name")

    def test_identified_reads_a_blank_glyph_by_name(self):
        tr = [("&#xfffd;", "lscript", 10.0, 20.0, "CMMI10")]
        self.assertEqual(judge.identified([self.g("&#xfffd;", 10.0, "CMMI10")], tr)[0][0], "&#x2113;")

    def test_picture_fonts_are_drawing(self):
        g = self.g
        cs = [g("&#xfffd;", 10.0, "ABCDEF+XYDASH10"), g("&#xfffd;", 20.0, "XYATIP10"), g("a", 30.0, "CMMI10"),
              g("&#xfffd;", 40.0, "CMEX10")]
        tr = [("&#xfffd;", "d69", 10.0, 20.0, "XYDASH10"), ("&#xfffd;", "d47", 20.0, 20.0, "XYATIP10"),
              ("a", "a", 30.0, 20.0, "CMMI10"), ("&#xfffd;", "radicalvertex", 40.0, 20.0, "CMEX10")]
        keep, drawn = judge.picture_glyphs(cs, tr, set())
        self.assertEqual([c[1] for c in drawn], [10.0, 20.0])
        self.assertEqual([c[1] for c in keep], [30.0, 40.0], "a letter and a TeX piece stay")

    def test_type3_marks_are_drawing_and_a_type3_text_font_is_not(self):
        """outside arxiv.1507.08039 p11: nameless Type 3 fonts drawing marks named "0"; a Type 3 font with one letter
        that names itself is a text font, and its blank glyphs stay"""
        g = self.g
        cs = [g("&#xfffd;", 10.0, "Type3 (201 0 R)"), g("&#xfffd;", 20.0, "Type3 (201 0 R)"),
              g("&#xfffd;", 30.0, "Type3 (99 0 R)"), g("e", 40.0, "Type3 (99 0 R)"),
              g("&#xfffd;", 50.0, "Marks")]
        tr = [("&#xfffd;", "0", 10.0, 20.0, "Type3 (201 0 R)"), ("&#xfffd;", "0", 20.0, 20.0, "Type3 (201 0 R)"),
              ("&#xfffd;", "a12", 30.0, 20.0, "Type3 (99 0 R)"), ("e", "e", 40.0, 20.0, "Type3 (99 0 R)"),
              ("&#xfffd;", "g3", 50.0, 20.0, "Marks")]
        keep, drawn = judge.picture_glyphs(cs, tr, {"Marks"})
        self.assertEqual([c[1] for c in drawn], [10.0, 20.0, 50.0])
        self.assertEqual([c[1] for c in keep], [30.0, 40.0])
        keep, drawn = judge.picture_glyphs(cs, tr, set())
        self.assertEqual([c[1] for c in drawn], [10.0, 20.0], "a named font only where pdffonts says Type 3")


class ChanceryMathcal(unittest.TestCase):
    """a page whose only script face is Zapf Chancery sets \\mathcal from pzc (`script_preamble`), at the scale the page
    draws it against its text (`chancery_scale`, measured per page): held-out lib:81173ff3c8a2 p219, \\mathcal{H} at
    12.26 pt in 10.91 pt text, 28 glyph findings of the same character in MathPix"""
    #: several letters along one line, as lib:81173ff3c8a2 p219 sets them: at 1.0 a later \\mathcal letter
    #: drifts from its place by the narrower ones before it (that page: 14 of 29 flagged unscaled, 1 scaled)
    LINE = ("Let $\\mathcal{H}\\mathcal{C}\\mathcal{H}$ be $\\mathcal{HHC}$ and $\\mathcal{C}\\mathcal{H}$ its $\\mathcal{HCH}$, with $\\mathcal{H}$ in $\\mathcal{C}$ here.")

    def run_page(self, d, name, shape, read):
        return _accent_case(d, name, self.LINE, read, "\\usepackage{times}\\DeclareFontFamily{OT1}{zc}{}"
                            "\\DeclareFontShape{OT1}{zc}{m}{it}{<-> " + shape + "pzcmi7t}{}"
                            "\\DeclareMathAlphabet{\\mathcal}{OT1}{zc}{m}{it}\n", route="glyph", setter=False)

    def test_a_scaled_chancery_mathcal_is_set_as_the_page_scales_it(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-pzc-") as d:
            res, out = self.run_page(d, "scaled", "s*[1.12] ", self.LINE)
            zc = [ln.split() for ln in out if ln.startswith("G ") and "Chancery" in ln.split()[11]]
            self.assertEqual("".join(g[2] for g in zc), "HCHHHCCHHCHHC", out)
            self.assertEqual([g for g in zc if g[-1] != "-"], [], "\\\\mathcal{H} set as the page sets it")
            cs = judge.chars(os.path.join(d, "scaled", "page.pdf"), 1, 1)[0]
            self.assertAlmostEqual(judge.chancery_scale(cs), 1.12, delta=0.005)
            tex = open(os.path.join(d, "scaled", "w", "lines.tex")).read()
            self.assertRegex(tex, r"\{inkpzc\}\{m\}\{it\}\{<-> s\*\[1\.1[12]\d*\] pzcmi7t\}",
                             "the reading's \\mathcal is set at the page's scale")
            # a plain H for the page's \\mathcal{H} stays a finding
            res, out = self.run_page(d, "plain", "s*[1.12] ", self.LINE.replace("\\mathcal{H}", "H"))
            self.assertGreaterEqual(res["glyph"] + res["style"], 1)

    def test_an_unscaled_chancery_takes_pzc_alone(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-pzc-") as d:
            res, out = self.run_page(d, "plain", "", self.LINE)
            self.assertEqual([ln for ln in out if ln.startswith("G ") and ln.split()[-1] == "g"], [])
            cs = judge.chars(os.path.join(d, "plain", "page.pdf"), 1, 1)[0]
            self.assertEqual(judge.chancery_scale(cs), 1.0)
            self.assertEqual(judge.chancery_preamble(r"\DeclareMathAlphabet{\mathcal}{OT1}{pzc}{m}{it}", cs), "")

    def test_the_scale_is_the_pages_own(self):
        t = lambda font, size, base=100.0: ("H", 0, base, 0, 0, 1, 1, font, size)
        self.assertEqual(judge.chancery_scale([t("Times-Roman", 10.0)] * 3), 1.0, "no Chancery")
        self.assertEqual(judge.chancery_scale([t("Times-Roman", 10.0)] * 3 + [t("ZapfChancery-MediumItalic", 10.05)]),
                         1.0, "within TeX's 1%")
        self.assertEqual(judge.chancery_scale([t("Times-Roman", 10.0)] * 3 + [t("ZapfChancery-MediumItalic", 9.0)]), 0.9)
        # maths on the baseline does not vote: scripts at 6.974 bp in 9.96 bp text (board lib:3fe71b4ef018 p328's)
        self.assertEqual(judge.chancery_scale([t("Times-Roman", 9.96)] * 2 + [t("CMMI7", 6.974)] * 5
                                              + [t("ZapfChancery-MediumItalic", 11.16)]), 1.12)
        self.assertEqual(judge.chancery_preamble("", [t("Times-Roman", 10.0), t("ZapfChancery-MediumItalic", 9.0)]), "",
                         "only where \\\\mathcal is pzc")


class NewtxPageKeepsItsCalAndBbold(unittest.TestCase):
    """a newtxmath[libertine] page whose \\mathcal is CMSY's (an older newtxmath kept it) and whose \\mathbb is bbold's:
    both declared after newtxmath, which takes them back (arxiv.2006.07859 p4-p7: \\mathcal{E} in CMSY9, 8 glyph
    findings; arxiv.1910.03262 p4, p5: \\mathbb{1} in BBOLD10 drawn as msbm's ⊮, 7). The page's text layer may write the
    calligraphic E as U+2130 (the arxiv page does), which is still a letter of CMSY's (kind "S")"""
    LINE = "Let $\\mathcal{E}(x) = \\mathbb{1}_A$ hold, with $x + y = 2$ and \\textit{fields} of $f(x)$ here."
    PRE = ("\\usepackage{libertine}\\usepackage[libertine]{newtxmath}\\DeclareMathAlphabet{\\mathcal}{OMS}{cmsy}{m}{n}"
           "\\usepackage{bbold}\n")

    def run_page(self, d, name, read, script=False):
        orig = judge.stext
        fake = lambda pdf, page, *a: re.sub(r'(<font name="[^"]*CMSY[^"]*"[^>]*>(?:(?!<font ).)*?)<char c="E"',
                                             r'\1<char c="&#x2130;"', orig(pdf, page, *a), flags=re.S)
        with mock.patch.object(judge, "stext", fake if script else orig):
            res, out = _accent_case(d, name, self.LINE, read, self.PRE, route="glyph", setter=False)
            pre = judge.font_preamble(os.path.join(d, name, "page.pdf"), 1)[1]
        return res, out, pre

    def test_the_page_sets_both_as_it_prints_them(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-newtxcal-") as d:
            for name, script in (("plain", False), ("script", True)):
                res, out, pre = self.run_page(d, name, self.LINE, script)
                g = [ln.split() for ln in out if ln.startswith("G ")]
                self.assertEqual([x for x in g if x[-1] == "g" and x[2] in ("E", "&#x45;", "1", "&#x2130;")], [],
                                 (name, [x for x in g if x[-1] != "-"]))
                at = lambda t: pre.index(t)
                self.assertGreater(at(judge.CM_CAL), at("newtxmath"), name)
                self.assertGreater(at("{bbold}"), at("newtxmath"), name)
            res, out, _ = self.run_page(d, "wrong", self.LINE.replace("{E}", "{F}"))
            self.assertGreaterEqual(res["glyph"] + res["a_unpaired"], 1, "a wrong letter is still a finding")


class FdsymbolPage(unittest.TestCase):
    """a page whose symbols are fdsymbol's (FdSymbolA..F) is set with fdsymbol (MATHFAM): its | and \\rangle are that
    package's designs, not CMSY's (arxiv.2104.05122 p2, p7: kets |i\\rangle, 22 glyph findings in 5 rectangles)"""
    LINE = "Let $|\\psi\\rangle = a|0\\rangle + b|1\\rangle$ hold, with $x \\leq y$ and \\textit{fields} of $f(x)$ here."

    def test_the_page_sets_its_kets_in_fdsymbol(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-fdsymbol-") as d:
            res, out = _accent_case(d, "fd", self.LINE, self.LINE, "\\usepackage{fdsymbol}\n", route="glyph", setter=False)
            pre = judge.font_preamble(os.path.join(d, "fd", "page.pdf"), 1)[1]
            self.assertIn("\\usepackage{fdsymbol}", pre)
            g = [ln.split() for ln in out if ln.startswith("G ")]
            self.assertTrue([x for x in g if "FdSymbol" in x[11]], "the fixture draws FdSymbol")
            self.assertEqual([x for x in g if x[-1] == "g" and "FdSymbol" in x[11]], [], [x for x in g if x[-1] != "-"])
            res, out = _accent_case(d, "cm", self.LINE, self.LINE, "", route="glyph", setter=False)
            self.assertNotIn("fdsymbol", judge.font_preamble(os.path.join(d, "cm", "page.pdf"), 1)[1], "a CM page")


class RawQuoteOnAnOT1Page(unittest.TestCase):
    """a raw " in the reading's text on an OT1 Computer Modern page prints as that page's TeX prints it, cmr's closing
    quote (OT1_QUOTES; outside arxiv.2603.05061 p3: \\text{"="} printed as ”=”)"""
    LINE = 'He said "yes" to it, and the word "fields" stands here in the text of the page as printed.'

    def test_the_quote_is_the_pages_closing_quote(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-rawquote-") as d:
            res, out = _accent_case(d, "q", self.LINE, self.LINE, route="glyph", setter=False)
            g = [ln.split() for ln in out if ln.startswith("G ")]
            quotes = [x for x in g if x[2] == "&#x201d;"]
            self.assertEqual(len(quotes), 4, out[:3])
            self.assertEqual([x for x in quotes if x[-1] != "-"], [])
            self.assertEqual([x for x in g if x[-1] == "g"], [])
            # the other way round: a wrong character beside the quotes is still one
            res, out = _accent_case(d, "w", self.LINE, self.LINE.replace("yes", "yas"), route="glyph", setter=False)
            self.assertEqual([x.split()[2:4] for x in out if x.startswith("G ") and x.split()[-1] == "g"], [["e", "a"]])


    def test_a_page_whose_quotes_are_typewriter_keeps_the_straight_one(self):
        # outside arxiv.1301.1702 p7: its raw " are CMTT10's straight quote; rewritten as cmr's, 16 became glyph findings
        page = r'He said \texttt{"yes"} and \texttt{"no"} to it, and the word fields stands here as printed.'
        read = 'He said "yes" and "no" to it, and the word fields stands here as printed.'
        with tempfile.TemporaryDirectory(prefix="test-judge-ttquote-") as d:
            res, out = _accent_case(d, "tt", page, read, route="glyph", setter=False)
            g = [ln.split() for ln in out if ln.startswith("G ")]
            quotes = [x for x in g if x[2] == "&quot;"]
            self.assertEqual(len(quotes), 4, out[:3])
            self.assertEqual([x[3] for x in quotes], ["&quot;"] * 4)
            self.assertEqual([x for x in quotes if x[-1] == "g"], [])
            pdf = os.path.join(d, "tt", "page.pdf")
            self.assertFalse(judge.ot1_raw_quote_is_cmr(pdf, 1))
            res, out = _accent_case(d, "rm", read, read, route="glyph", setter=False)
            self.assertTrue(judge.ot1_raw_quote_is_cmr(os.path.join(d, "rm", "page.pdf"), 1))

    def test_text_quotes_only_hex_marks_and_tikzcd_labels_stay(self):
        # outside arxiv.2603.05061 p3, arxiv.math-ph_0212032 p8 and arxiv.2103.01507 p177: a " made active everywhere
        # set the first and left the other two NOT_COMPILED
        q = judge.ot1_text_quotes
        R = r"\textquotedblright{}"
        self.assertEqual(q(r'\[ K(t) \,\text{"="}\, \delta \]'), r'\[ K(t) \,\text{' + R + "=" + R + r'}\, \delta \]')
        self.assertEqual(q(r'\[ \mathit{\char"B4\&map\char"B4} \]'), r'\[ \mathit{\char"B4\&map\char"B4} \]')
        tikz = r'\[ \begin{tikzcd} A \arrow[r, "\textup{ev}_{x}"] & B \end{tikzcd} \]'
        self.assertEqual(q(tikz), tikz)
        self.assertEqual(q(r'said "yes", $a"$ and \"u'), "said " + R + "yes" + R + r', $a"$ and \"u')
        self.assertEqual(q(r'\[ \text{a} " \mbox{"} \]'), r'\[ \text{a} " \mbox{' + R + r'} \]')

class SizeVoteFixedFaces(unittest.TestCase):
    """only the faces whose size does not follow the text stay out of a line's size vote (SIZEVOTE_SKIP): CMEX and
    LMMathExtension10 (and EUEX) keep their design size, MSAM's arrows may be larger than the text; Euler and MSBM's
    letters are set at their line's size and vote, and a lone Euler base holds the line's size as a CMMI base does
    (MATHBASE). Sizes measured on the pages named"""

    @staticmethod
    def size(glyphs):
        cs = [(t, x, y, x, y - z * 0.7, x + z * 0.5, y, f, z) for t, x, y, f, z in glyphs]
        voters, dflt = judge.size_voters(cs)
        bases = tuple(c[8] for c, v in zip(cs, voters) if v and re.search(judge.MATHBASE, c[7]))
        return judge.line_size(cs, voters, True, dflt, bases), voters

    def test_latin_moderns_extension_font_does_not_vote(self):
        """arxiv.2408.11646 p75: \\sum_{k=0}^n {n\\choose k} z^k at script size, the \\sum and parentheses at 9.96 bp"""
        g = [("s", 0, 100, "LMMathExtension10-Regular", 9.963), ("(", 20, 100, "LMMathExtension10-Regular", 9.963),
             (")", 40, 100, "LMMathExtension10-Regular", 9.963), ("n", 30, 100, "LMMathItalic7-Regular", 6.974),
             ("z", 50, 100, "LMMathItalic7-Regular", 6.974), ("k", 2, 104, "LMMathItalic5-Regular", 4.981),
             ("n", 2, 92, "LMMathItalic5-Regular", 4.981), ("k", 30, 106, "LMMathItalic5-Regular", 4.981),
             ("k", 55, 96, "LMMathItalic5-Regular", 4.981), ("0", 6, 104, "LMRoman5-Regular", 4.981)]
        size, voters = self.size(g)
        self.assertAlmostEqual(size, 6.974, places=3)
        self.assertEqual([v for (_, _, _, f, _), v in zip(g, voters) if "Extension" in f], [False] * 3)

    def test_euler_letters_vote_against_their_cmsy8_scripts(self):
        """arxiv.1407.4737 p12: H_{*}(Y, Y \\setminus \\mathcal{B}) ..., Euler letters at 10.91 bp beside CMSY8 at
        7.97; left out, the line was set at 7.97"""
        g = [(c, 10 * i, 100, f, 10.909) for i, (c, f) in enumerate(
            [("H", "EUFM10"), ("Y", "EURM10"), ("Y", "EURM10"), ("B", "EUSM10"), ("H", "EUFM10"), ("n", "EURM10"),
             ("B", "EUSM10"), ("H", "EUFM10")])]
        g += [("*", 8, 104, "CMSY8", 7.97), ("*", 48, 94, "CMSY8", 7.97), ("-", 58, 94, "CMSY8", 7.97)]
        self.assertAlmostEqual(self.size(g)[0], 10.909, places=3)

    def test_a_lone_euler_base_holds_the_size(self):
        """arxiv.1407.4737 p9: \\bigcap_{i=1}^s \\mathcal{H}_i^+, one EUSM10 base at 10.91 beside six scripts at 7.97"""
        g = [("H", 20, 100, "EUSM10", 10.909), ("i", 2, 104, "EURM10", 7.97), ("1", 8, 104, "EURM10", 7.97),
             ("s", 4, 90, "EURM10", 7.97), ("i", 28, 104, "EURM10", 7.97), ("+", 28, 94, "EUFM10", 7.97),
             ("=", 5, 104, "EUFM10", 7.97)]
        self.assertAlmostEqual(self.size(g)[0], 10.909, places=3)
        self.assertTrue(re.search(judge.MATHBASE, "EUSM10") and re.search(judge.MATHBASE, "ABCDEF+MSBM10"))
        self.assertFalse(re.search(judge.SIZEVOTE_SKIP, "EURM10") or re.search(judge.SIZEVOTE_SKIP, "MSBM10"))
        self.assertTrue(re.search(judge.SIZEVOTE_SKIP, "CMEX10") and re.search(judge.SIZEVOTE_SKIP, "LatinModernMath-Regular"))

    def test_amsas_arrows_larger_than_the_text_do_not_vote(self):
        """outside arxiv.2004.05631v1 p25 (mathpazo): a display of URWPalladioL at 9.963 bp over scripts at 7.572,
        CMEX pieces at 9.963 and two MSAM10 \\leftrightsquigarrow at 10.381; voting, the arrows set it at 10.381"""
        g = [(c, 12 * i, 100, "URWPalladioL-Roma", 9.963) for i, c in enumerate("frutgen")]
        g += [(c, 12 * i + 8, 104, "URWPalladioL-Roma", 7.572) for i, c in enumerate("orangepu")]
        g += [(c, 12 * i + 8, 104, "PazoMath-Italic", 7.572) for i, c in enumerate("\u03c0\u03c0")]
        g += [("&#x21ad;", 100, 100, "ABCDEF+MSAM10", 10.381), ("&#x21ad;", 130, 100, "ABCDEF+MSAM10", 10.381)]
        g += [("&#x221a;", 60, 100, "CMEX10", 9.963), ("[", 0, 100, "CMEX10", 9.963)]
        size, voters = self.size(g)
        self.assertAlmostEqual(size, 9.963, places=3)
        self.assertEqual([v for (_, _, _, f, _), v in zip(g, voters) if "MSAM" in f], [False] * 2)
        self.assertTrue(re.search(judge.SIZEVOTE_SKIP, "EUEX10"))

    def test_a_cancel_strokes_picture_glyphs_do_not_vote(self):
        """outside arxiv.2010.14265 p11: X_{\\pi(j)} \\cancel{\\perp\\!\\!\\perp}_P X_{\\pi(k)} ..., base glyphs at 9.963 bp on
        407.97, scripts at 6.974 on 409.46, the stroke's two LINE10 glyphs at 9.963 on 409.40 and 408.48"""
        g = [(c, 10 * i, 407.97, f, 9.963) for i, (c, f) in enumerate(
            [("X", "NimbusRomNo9L-ReguItal"), ("X", "NimbusRomNo9L-ReguItal"), ("P", "NimbusRomNo9L-ReguItal"),
             ("|", "txsy"), ("{", "txsy"), ("X", "NimbusRomNo9L-ReguItal")])]
        g += [(c, 10 * i + 7, 409.46, f, 6.974) for i, (c, f) in enumerate(
            [("&#x3c0;", "rtxmi"), ("(", "NimbusRomNo9L-Regu"), ("j", "NimbusRomNo9L-ReguItal"),
             (")", "NimbusRomNo9L-Regu"), ("&#x3c0;", "rtxmi"), ("(", "NimbusRomNo9L-Regu"),
             ("k", "NimbusRomNo9L-ReguItal"), (")", "NimbusRomNo9L-Regu")])]
        g += [("&#x1a;", 30, 409.40, "ABCDEF+LINE10", 9.963), ("&#x1a;", 34, 408.48, "ABCDEF+LINE10", 9.963)]
        size, voters = self.size(g)
        self.assertAlmostEqual(size, 9.963, places=3)
        self.assertEqual([v for (_, _, _, f, _), v in zip(g, voters) if "LINE" in f], [False] * 2)

    def test_msbms_letters_vote_and_its_relations_do_not(self):
        g = [("&#x211d;", 0, 100, "MSBM10", 10.95), ("R", 10, 100, "MSBM10", 10.95), ("&#x2270;", 20, 100, "MSBM10", 10.95),
             ("&#x21ad;", 30, 100, "MSAM10", 10.95), ("x", 40, 100, "CMMI10", 10.95)]
        self.assertEqual(self.size(g)[1], [True, True, False, False, True])



class ReadingsOwnScaledBox(unittest.TestCase):
    """a reading's \resizebox{\textwidth}{!}{$...$} (outside arxiv.1910.05241 p26: seven 10-column matrices of digits,
    rendered at 5.5 times the page's size): its array's & are the array's inside the box's $, its \textwidth is the
    page's, and its line is set at the page's text size for the box to scale once"""
    # p26's own layout: ten p{0.17\textwidth} columns, scaled to about 0.55. Their width is the text width's, not the
    # font's, so the line's own size changes the box's scale (an array of c columns scales the same from any size)
    MATRIX = (r"\[\resizebox{\textwidth}{!}{$\left(\begin{array}{" + "p{0.17\\textwidth}" * 10 + "}" +
              r" \\ ".join(" & ".join(str(1234567 + 1111 * (r * 10 + c)) for c in range(10)) for r in range(3)) +
              r"\end{array}\right)$}\]")

    def test_an_ampersand_in_a_dollar_inside_a_display_is_the_arrays(self):
        t = judge.latex_text(r"\[ \resizebox{\textwidth}{!}{$ \begin{array}{cc} a & b \end{array} $} \]")
        self.assertNotIn(r"\&", t)
        self.assertEqual(judge.latex_text("Smith & Wesson, $a$ & b"), r"Smith \& Wesson, $a$ \& b")

    def test_the_pages_text_width_leaves_out_a_stray_mark(self):
        g = lambda x0, x1: ("a", x0, 0, x0, 0, x1, 10, "CMR10", 10.0)
        ac = [g(72 + i % 400, 82 + i % 400) for i in range(1000)] + [g(560, 566)]
        self.assertAlmostEqual(judge.page_text_width(ac), 410 - 0, delta=12)
        self.assertEqual(judge.page_text_width([]), 0.0)

    def test_the_text_size_is_the_letters(self):
        # p26's measured counts: 3035 digits at 5.54 bp in scaled boxes, 252 letters at 10.909
        g = lambda t, z: (t, 0, 0, 0, 0, 1, 1, "CMR10", z)
        ac = [g("7", 5.54)] * 3035 + [g("a", 10.909)] * 252 + [g("2", 7.97)] * 103
        self.assertEqual(judge.letter_size(ac, 5.54), 10.909)
        self.assertEqual(judge.letter_size([g("7", 5.54)], 9.0), 9.0)

    def test_a_line_of_a_scaled_box_alone_is_set_at_the_text_size(self):
        # the reading's line holds the matrix only, as on p26: its own glyphs are the box's digits
        page = "Words in the text of the page above the matrix here, and some more of them. " + self.MATRIX
        with tempfile.TemporaryDirectory(prefix="test-judge-resize1-") as d:
            w = os.path.join(d, "p")
            os.makedirs(w)
            with open(os.path.join(w, "page.tex"), "w") as fh:
                fh.write("\\documentclass[10pt]{article}\n\\usepackage[margin=2.5cm]{geometry}\n\\usepackage{graphicx}\n"
                         "\\pagestyle{empty}\n\\begin{document}\n\\noindent " + page + "\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=w,
                           capture_output=True, check=True)
            pdf = os.path.join(w, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True,
                               check=True).stdout
            bs = [tuple(float(v) for v in m) for m in WORD.findall(x)]
            ys = sorted(v[1] for v in bs)
            top = max(v[3] for v in bs if v[1] == ys[0]) + 4           # below the text line
            bs = [v for v in bs if v[1] > top]
            b = (min(v[0] for v in bs), min(v[1] for v in bs), max(v[2] for v in bs), max(v[3] for v in bs))
            wpt, hpt = judge.page_size(pdf, 1)
            k = 200 / 72
            doc = {"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k), "lines": [
                {"type": "math", "text": self.MATRIX, "region": {
                    "top_left_x": int(b[0] * k) - 4, "top_left_y": int(b[1] * k) - 4,
                    "width": int((b[2] - b[0]) * k) + 8, "height": int((b[3] - b[1]) * k) + 8}}]}]}
            lj = os.path.join(w, "r.lines.json")
            with open(lj, "w") as fh:
                json.dump(doc, fh)
            out = io.StringIO()
            os.makedirs(os.path.join(w, "w"))
            judge.judge(pdf, 1, lj, os.path.join(w, "w"), out=out, route="glyph", setter=False,
                        extra_pre="\\usepackage{graphicx}")
        sized = [ln.split() for ln in out.getvalue().splitlines() if ln.startswith("# size ")]
        self.assertEqual(len(sized), 1, out.getvalue()[:300])
        self.assertAlmostEqual(float(sized[0][6]), 1.0, delta=0.05, msg=sized)   # as below

    def test_the_box_scales_the_line_once(self):
        line = "Words in the text of the page above the matrix here. " + self.MATRIX
        with tempfile.TemporaryDirectory(prefix="test-judge-resize-") as d:
            res, out = _accent_case(d, "rb", line, line, "\\usepackage{graphicx}\n", route="glyph", setter=False,
                                    extra_pre="\\usepackage{graphicx}")   # as a rectangle's packages column
        sized = [ln.split() for ln in out if ln.startswith("# size ")]
        self.assertEqual(len(sized), 1, out[:3])
        # 1.001 here, p26 1.009; the line scaled twice reads 0.51, the snippet's own \textwidth 1.105, the array's &
        # escaped 9.2
        self.assertAlmostEqual(float(sized[0][6]), 1.0, delta=0.05, msg=sized)

class ReadingsOwnSizeSwitch(unittest.TestCase):
    """a reading's \\small and \\large are its page's class's (size12.clo on a 12 pt page), and its own larger glyphs
    are no base above scripts (outside arxiv.2309.13736 p6: a matrix of 11.96 bp digits with two \\text{\\large 0}
    at 14.35 bp, set at 14.4 with its \\large at 12: ratio 0.75, 44 glyph findings)"""
    # p6's shape: a block matrix of digits on several rows, two of its blocks a lone \text{\large 0}
    MATRIX = (r"\[\begin{pmatrix}\begin{array}{c|c}\begin{matrix} 0 & 1 \\ 1 & 0 \end{matrix} & "
              r"\begin{matrix} \text{\large 0} \end{matrix} \\ \hline \begin{matrix} \text{\large 0} \end{matrix} & "
              r"\begin{matrix} 0 & 1 \\ 1 & 0 \end{matrix}\end{array}\end{pmatrix}\]")

    def test_the_switches_are_the_pages_class(self):
        g = lambda z: [("a", 0, 0, 0, 0, 0, 0, "CMR12", z)] * 5
        got = judge.class_sizes(g(11.9552))
        self.assertIn(r"\DeclareRobustCommand\large{\@setfontsize\large{14.4}{18}}", got)
        self.assertIn(r"\DeclareRobustCommand\small{\@setfontsize\small{10.95}{13.6}}", got)
        self.assertIn(r"\DeclareRobustCommand\small{\@setfontsize\small{10}{12}}", judge.class_sizes(g(10.9091)))
        # a 9 pt page (outside arxiv.1705.02667 p4, sig-alternate: Times at 9.056 bp): size9.clo's 8 pt \small
        self.assertIn(r"\DeclareRobustCommand\small{\@setfontsize\small{8}{9}}", judge.class_sizes(g(9.056)))
        self.assertEqual(judge.class_sizes(g(9.9626)), "")      # the judge's own class
        self.assertEqual(judge.class_sizes([]), "")

    def test_a_larger_switch_names_no_base(self):
        self.assertTrue(judge.LARGER.search(r"\text{\large 0}"))
        self.assertFalse(judge.LARGER.search(r"\largest + \small x"))
        # p6's glyphs: digits at 11.955 on four rows, two \large zeros at 14.346 beside them
        g = lambda t, x, y, z: (t, x, y, x, y - 0.66 * z, x + 0.49 * z, y, "CMR12", z)
        cs = [g("0", 267.84 + 7.3 * (i % 4), 541.24 + 14.45 * (i // 4), 11.9552) for i in range(16)]
        cs += [g("0", 322.59, 562.91, 14.3462), g("0", 259.33, 621.09, 14.3462)]
        self.assertEqual(judge.line_size(cs, [True] * len(cs), True, 11.9552), 14.3462)    # read as a base
        self.assertEqual(judge.line_size(cs, [True] * len(cs), True, 11.9552, larger=True), 11.9552)

    def test_the_matrix_is_set_at_the_pages_sizes(self):
        line = "Words in the text of the page above the matrix, at the page's own size. " + self.MATRIX
        with tempfile.TemporaryDirectory(prefix="test-judge-sizesw-") as d:
            res, out = _accent_case(d, "sw", line, line, "\\usepackage{amsmath}\n", route="glyph", setter=False,
                                    size="12pt")
        sized = [ln.split() for ln in out if ln.startswith("# size ")]
        self.assertEqual(len(sized), 1, out[:3])
        self.assertAlmostEqual(float(sized[0][6]), 1.0, delta=0.05, msg=sized)
        j1 = next(ln.split() for ln in out if ln.startswith("JUDGE1 "))
        self.assertEqual(j1[j1.index("glyph") + 1], "0", [ln for ln in out if ln.startswith("G ")])

    def test_a_lines_own_switch_sizes_it_through_one_rule(self):
        # the same glyphs as above, judged against the line dict as either side of the page reads it
        g = lambda t, x, y, z: (t, x, y, x, y - 0.66 * z, x + 0.49 * z, y, "CMR12", z)
        cs = [g("0", 267.84 + 7.3 * (i % 4), 541.24 + 14.45 * (i // 4), 11.9552) for i in range(16)]
        cs += [g("0", 322.59, 562.91, 14.3462), g("0", 259.33, 621.09, 14.3462)]
        size = lambda text: judge.reading_line_size(cs, [True] * len(cs), {"type": "math", "text": text}, 11.9552)
        self.assertEqual(size(r"\(\begin{array}{cc} 0 & \text{\large 0} \end{array}\)"), 11.9552)
        self.assertEqual(size(r"\(\begin{array}{cc} 0 & \text{0} \end{array}\)"), 14.3462)

    def test_a_scriptstyle_formula_is_set_at_its_text_size(self):
        """outside arxiv.1704.03940 p5, 11 pt: \\scriptstyle \\mathcal{L}(q,d^+, ...), CM8 glyphs at 7.97 bp on 276.5,
        its scripts CMR6 and CMSY6 at 5.978 on 273.7; the page's text at 10.909"""
        g = lambda t, x, y, f, z: (t, x, y, x, y - 0.7 * z, x + 0.5 * z, y, f, z)
        cs = [g(t, 88 + 5 * i, 276.5, f, 7.97) for i, (t, f) in enumerate(
            [("L", "CMSY8"), ("(", "CMR8"), ("q", "CMMI8"), ("d", "CMMI8"), ("d", "CMMI8"), (")", "CMR8"),
             ("m", "CMTI8"), ("a", "CMTI8"), ("x", "CMTI8"), ("0", "CMR8"), ("1", "CMR8"), ("r", "CMTI8")])]
        cs += [g("+", 104, 273.7, "CMR6", 5.978), g("-", 114, 273.7, "CMSY6", 5.978)]
        size = lambda text: judge.reading_line_size(cs, [True] * len(cs), {"type": "math", "text": text}, 10.909)
        self.assertEqual(size(r"\scriptstyle \mathcal{L}(q,d^+, d^-)"), 10.909)
        self.assertEqual(size(r"\[ \scriptstyle \mathcal{L}(q,d^+, d^-) \]"), 10.909)
        self.assertAlmostEqual(size(r"\mathcal{L}(q,d^+, d^-)"), 7.97, places=3)        # no switch: as measured
        self.assertAlmostEqual(size(r"x \scriptstyle y"), 7.97, places=3)                # not the whole line's
        # measured at another size than the text size's script size: the switch is not what made it small
        self.assertAlmostEqual(judge.reading_line_size(cs, [True] * len(cs), {"type": "math", "text": r"\scriptstyle x"},
                                                       9.963), 7.97, places=3)

    def test_a_peer_readings_lines_are_sized_by_the_same_rule(self):
        """the setter's peer reading: each of its lines goes through `reading_line_size`, as the judged reading's do"""
        line = "Hilbert and Noether wrote about rings, fields and their ideals here."
        with tempfile.TemporaryDirectory(prefix="test-judge-peersize-") as d:
            _accent_case(d, "alone", line, line)
            lj = os.path.join(d, "alone", "r.lines.json")
            with open(lj) as fh:
                doc = json.load(fh)
            doc["pages"][0]["lines"][0]["text"] = line.replace("here", "there")
            peer = os.path.join(d, "peer.lines.json")
            with open(peer, "w") as fh:
                json.dump(doc, fh)
            seen, real = [], judge.reading_line_size
            spy = lambda cs, votes, ln, default: seen.append(ln["text"]) or real(cs, votes, ln, default)
            wd = os.path.join(d, "withpeer")
            os.makedirs(wd)
            out = io.StringIO()
            with mock.patch.object(judge, "reading_line_size", spy):
                judge.judge(os.path.join(d, "alone", "page.pdf"), 1, lj, wd, out=out, peers=[peer])
        self.assertIn("set by setter", out.getvalue())
        self.assertIn(line, seen)
        self.assertIn(line.replace("here", "there"), seen)


class LineRenderedSize(unittest.TestCase):
    """judge.out's "# size L<i> <pairs> <page bp> <rendered bp> <ratio>": how large each line was set against the
    page, from its pairs of one character (arxiv.2104.05122 p11: 9.963 against 11.357, ratio 1.140)"""

    def test_the_medians_of_one_characters_pairs(self):
        g = lambda t, z: (t, 0, 0, 0, 0, 1, 1, "F", z)
        pairs = [(g("a", 10.0), g("a", 11.4)), (g("b", 10.0), g("b", 11.4)), (g("2", 7.0), g("2", 7.98)),
                 (g("x", 10.0), g("y", 30.0)), (g("c", 0.0), g("c", 11.4))]
        self.assertEqual(judge.line_rendered_size(pairs), "3 10.000 11.400 1.140")
        self.assertEqual(judge.line_rendered_size([(g("x", 10.0), g("y", 10.0))]), "")

    def test_each_judged_line_carries_one_and_it_is_no_finding(self):
        line = "Let $x^2 + y = z$ hold for \\textit{fields} of $f(x)$ here and there."
        with tempfile.TemporaryDirectory(prefix="test-judge-size-") as d:
            res, out = _accent_case(d, "sz", line, line, "", route="glyph", setter=False)
        sized = [ln.split() for ln in out if ln.startswith("# size ")]
        self.assertEqual([x[2] for x in sized], ["L0"], out[:3])
        self.assertGreater(int(sized[0][3]), 10)
        self.assertAlmostEqual(float(sized[0][6]), 1.0, delta=0.01)
        self.assertFalse(re.search(r"^([A-Z]) L\d+ ", "\n".join(" ".join(x) for x in sized), re.M),
                         "a finding letter: eqlists' judge_fields would stop at it")


class CMCalUnderMathptmx(unittest.TestCase):
    """a mathptmx page whose calligraphic capitals CMSY draws, with no RSFS on it, keeps CMSY's \\mathcal (`CM_CAL`):
    mathptmx's own \\mathcal is rsfs10 (held-out rph8-g15q p8: \\mathcal{X}, \\mathcal{Y}, 34 glyph findings of the
    same character in ours and in MathPix)"""
    LINE = "Let $\\mathcal{X}$ and $\\mathcal{Y}$ be sets, with $x + y = 2$ and \\textit{fields} of $f(x)$ here."

    def test_the_page_sets_its_mathcal_in_cmsy(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-cmcal-") as d:
            res, out = _accent_case(d, "cal", self.LINE, self.LINE, "\\usepackage{times}\\usepackage{mathptmx}"
                                    "\\DeclareMathAlphabet{\\mathcal}{OMS}{cmsy}{m}{n}\n", route="glyph", setter=False)
            cal = [ln.split() for ln in out if ln.startswith("G ") and "CMSY" in ln.split()[11]]
            self.assertEqual([g[2] for g in cal], ["X", "Y"], out)
            self.assertEqual([g for g in cal if g[-1] == "g"], [], "\\mathcal{X} set as the page sets it")
            pre = judge.font_preamble(os.path.join(d, "cal", "page.pdf"), 1)[1]
            self.assertIn(judge.MATHPTMX, pre)
            self.assertIn(judge.CM_CAL, pre)
            # a wrong letter under it stays a finding
            res, out = _accent_case(d, "wrong", self.LINE, self.LINE.replace("{Y}", "{V}"), "\\usepackage{times}"
                                    "\\usepackage{mathptmx}\\DeclareMathAlphabet{\\mathcal}{OMS}{cmsy}{m}{n}\n",
                                    route="glyph", setter=False)
            self.assertGreaterEqual(res["glyph"] + res["a_unpaired"], 1)

    def test_not_where_rsfs_draws_it_nor_without_cmsy_capitals_nor_off_mathptmx(self):
        """the page's rsfs beside CMSY capitals (mathptmx's own \\mathcal is on it), a mathptmx page with no
        calligraphic capital, and a CM page: no CM_CAL"""
        both = ("Let $\\mathcal{X}$ and $\\cmcal{Y}$ be sets, with $x + y = 2$ and \\textit{fields} of $f(x)$ here.",
                "\\usepackage{times}\\usepackage{mathptmx}\\DeclareMathAlphabet{\\cmcal}{OMS}{cmsy}{m}{n}\n", True)
        plain = ("Let $x + y = 2$ and \\textit{fields} of $f(x)$ here.", "\\usepackage{times}\\usepackage{mathptmx}\n",
                 True)
        cm = (self.LINE, "", False)
        with tempfile.TemporaryDirectory(prefix="test-judge-cmcal-") as d:
            for name, (line, pre_tex, ptmx) in (("both", both), ("plain", plain), ("cm", cm)):
                _accent_case(d, name, line, line, pre_tex, route="glyph", setter=False)
                pdf = os.path.join(d, name, "page.pdf")
                pre = judge.font_preamble(pdf, 1)[1]
                self.assertEqual(judge.MATHPTMX in pre, ptmx, name)
                self.assertNotIn(judge.CM_CAL, pre, name)
            names = subprocess.run(["pdffonts", os.path.join(d, "both", "page.pdf")], capture_output=True,
                                   text=True).stdout
            self.assertIn("rsfs10", names)
            self.assertIn("CMSY10", names, "the fixture holds both alphabets")


class CMGreekUnderMathptmx(unittest.TestCase):
    """a page whose Latin maths letters are Times italic and whose Greek is CMMI's keeps CM's Greek under mathptmx
    (eqlists final-clean lib:9d15a1a1b1d3 p278, lib:ca0ee04488eb p74: \\rho in StandardSymL-Slant against CMMI)"""

    def test_where_cmmi_draws_the_greek(self):
        pre = [judge.MATHPTMX]
        kinds = {("Times-Italic", "L"): 200, ("CMMI10", "G"): 12, ("CMMI7", "G"): 4}
        got = judge.greek_preamble(kinds, pre)
        self.assertEqual(len(got), 1)
        self.assertIn("{OML}{cmm}{m}{it}", got[0], "the designed sizes where the page has CMMI7")
        self.assertIn("\\DeclareMathSymbol{\\rho}{\\mathord}{inkcmgreek}{\"1A}", got[0])
        self.assertIn("\\DeclareMathSymbol{\\partial}{\\mathord}{inkcmgreek}{\"40}", got[0])

    def test_one_cmmi10_at_every_size(self):
        got = judge.greek_preamble({("CMMI106", "G"): 31, ("MTMI8", "L"): 40}, [judge.MATHPTMX])
        self.assertIn("{<-> cmmi10}", got[0], "lib:9d15: one CMMI106 at 10, 7 and 5 pt")
        obf = judge.greek_preamble({("BgfcvfQdrswkNxkjlxQrmvwlBgyydnCMMI10", "G"): 9}, [judge.MATHPTMX])
        self.assertEqual(len(obf), 1, "an obfuscation prefix is cut first (lib:ca0e)")

    def test_not_without_mathptmx_or_cmmi_greek(self):
        self.assertEqual(judge.greek_preamble({("CMMI10", "G"): 12}, ["\\usepackage{times}"]), [])
        self.assertEqual(judge.greek_preamble({("StandardSymL-Slant", "G"): 12}, [judge.MATHPTMX]), [])

    def test_the_declarations_compile(self):
        with tempfile.TemporaryDirectory(prefix="test-cm-greek-") as d:
            with open(os.path.join(d, "g.tex"), "w") as fh:
                fh.write("\\documentclass{article}\\usepackage{amsmath,amssymb}\\usepackage{mathrsfs}"
                         "\\usepackage{times}\\usepackage{mathptmx}" + judge.cm_greek(True)
                         + "\\begin{document}$\\rho_{\\rho_{\\rho}}\\partial\\varepsilon$\\end{document}\n")
            r = subprocess.run(["pdflatex", "-interaction=nonstopmode", "g.tex"], cwd=d, capture_output=True,
                               text=True)
            self.assertEqual(r.returncode, 0, r.stdout[-800:])
            fonts = subprocess.run(["pdffonts", os.path.join(d, "g.pdf")], capture_output=True, text=True).stdout
            self.assertIn("CMMI10", fonts)
            self.assertNotIn("CMMI7", fonts, "CMMI10 at script size too")


@unittest.skipUnless(all(shutil.which(t) for t in ("fontforge", "kpsewhich")), "needs fontforge")
class SameNameFromThePage(unittest.TestCase):
    """a page font TeX also has by name is set from TeX's program with the page's outlines pasted in where they differ
    (Baker12PhD p74: CMSY10 /version 1.0 against TeX's 003.002, a right \\mathcal{T} flagged 25 times; 0 with the
    page's T). TeX's encoding and every glyph the page's subset lacks stay TeX's (c6cdfab, which set the subset
    itself, read RE4B-DE p559 at glyph 1971)"""

    BOX = ("import fontforge, sys\nf = fontforge.open(sys.argv[1])\n"
           "print('N', len([g for g in f if f[g].foreground]))\n"
           "for n in sys.argv[2:]:\n    print('B', n, *[round(v) for v in f[n].boundingBox()])\n")

    def boxes(self, path, *names):
        r = subprocess.run(["fontforge", "-quiet", "-lang=py", "-c", self.BOX, path] + list(names),
                           capture_output=True, text=True, timeout=120)
        got = {}
        for ln in r.stdout.splitlines():
            f = ln.split()
            if f and f[0] == "N":
                got["N"] = int(f[1])
            elif f and f[0] == "B":
                got[f[1]] = tuple(int(v) for v in f[2:])
        return got

    def test_tex_map(self):
        got = ownfont.tex_map("CMSY10")
        self.assertIn("cmsy10", [t for t, _ in got])
        self.assertTrue(all(not e.endswith(".pfb") for _, e in got), "the entry without its file")
        self.assertEqual(ownfont.tex_map("NoSuchFont-Regular"), [])

    def test_only_fonts_tex_has_and_the_page_embeds(self):
        with tempfile.TemporaryDirectory(prefix="test-same-") as d:
            self.assertEqual(ownfont.same_name_maps(["NoSuchFont"], lambda n: "/x.pfb", d), "")
            self.assertEqual(ownfont.same_name_maps(["CMSY10"], lambda n: None, d), "", "not embedded")

    def test_the_same_outlines_are_left_to_tex(self):
        # a pdflatex page's own CM is TeX's: no map, one preamble for the batch (JudgeBatch at 500acc8)
        tex = subprocess.run(["kpsewhich", "cmsy10.pfb"], capture_output=True, text=True).stdout.strip()
        with tempfile.TemporaryDirectory(prefix="test-same-") as d:
            self.assertEqual(ownfont.same_name_maps(["CMSY10"], lambda n: tex, os.path.join(d, "own")), "")

    def test_refused_truetype_and_other_units(self):
        """no map from a TrueType program (its quadratic outlines through a cubic pen lost parts: Chats-5 p6's DejaVu
        read 700 glyph findings) or from one in other units than TeX's (every glyph twice as tall: a CFF whose em
        fontforge reads as 0 keeps its own units)"""
        tex = subprocess.run(["kpsewhich", "cmsy10.pfb"], capture_output=True, text=True).stdout.strip()
        for ext, code in (("ttf", "f['T'].transform(psMat.scale(1.0, 0.8))"),
                          ("pfb", "[f[g].transform(psMat.scale(2.0)) for g in f]")):
            with tempfile.TemporaryDirectory(prefix="test-same-") as d:
                src = os.path.join(d, "page." + ext)
                subprocess.run(["fontforge", "-quiet", "-lang=py", "-c",
                                "import fontforge, psMat, sys\nf = fontforge.open(sys.argv[1])\n" + code
                                + "\nf.generate(sys.argv[2])\n", tex, src], capture_output=True, check=True, timeout=120)
                self.assertEqual(ownfont.same_name_maps(["CMSY10"], lambda n: src, os.path.join(d, "own")), "", ext)

    def test_a_redrawn_glyph_of_a_subset(self):
        """the page's subset (T and lessequal only, T redrawn) as Type 1 and as CFF, whose em fontforge reads as 0:
        T is the page's, lessequal and every glyph the subset lacks are TeX's"""
        tex = subprocess.run(["kpsewhich", "cmsy10.pfb"], capture_output=True, text=True).stdout.strip()
        ref = self.boxes(tex, "T", "lessequal", "A")
        for ext in ("pfb", "cff"):
            with tempfile.TemporaryDirectory(prefix="test-same-") as d:
                src = os.path.join(d, "page." + ext)
                subprocess.run(["fontforge", "-quiet", "-lang=py", "-c",
                                "import fontforge, psMat, sys\nf = fontforge.open(sys.argv[1])\n"
                                "for g in list(f):\n    if g not in ('T', 'lessequal', '.notdef'):\n"
                                "        f.removeGlyph(g)\n"
                                "f['T'].transform(psMat.scale(1.0, 0.8))\nf.generate(sys.argv[2])\n", tex, src],
                               capture_output=True, check=True, timeout=120)
                maps = ownfont.same_name_maps(["CMSY10"], lambda n: src, os.path.join(d, "own"))
                m = re.search(r"\\pdfmapline\{=cmsy10 CMSY10 <(\S+/S[0-9a-f]{10}-CMSY10\.pfb)\}", maps)
                self.assertIsNotNone(m, (ext, maps))
                got = self.boxes(m[1], "T", "lessequal", "A")
                self.assertEqual(got["N"], ref["N"], ext)
                self.assertEqual(got["lessequal"], ref["lessequal"], ext)
                self.assertEqual(got["A"], ref["A"], ext)
                self.assertNotEqual(got["T"], ref["T"], ext)
                self.assertAlmostEqual(got["T"][3], round(ref["T"][3] * 0.8), delta=2, msg=ext)

    def test_one_fontforge_gives_each_font_its_own_verdict(self):
        """same_name_fonts runs a page's fonts in one fontforge (18 starts a page cost 0.74 s, board 191): TeX's own
        outlines get a .none and a redrawn subset its pasted program, from one start; a job that raises (a program
        fontforge cannot open: it opens any file there is, so a missing one) gets its own .none with the error, and
        the job after it still gets its verdict"""
        tex = {n: subprocess.run(["kpsewhich", n + ".pfb"], capture_output=True, text=True).stdout.strip()
               for n in ("cmsy10", "cmr10")}
        with tempfile.TemporaryDirectory(prefix="test-same-", dir=os.environ.get("TMPDIR")) as d:
            redrawn = os.path.join(d, "page.pfb")
            subprocess.run(["fontforge", "-quiet", "-lang=py", "-c",
                            "import fontforge, psMat, sys\nf = fontforge.open(sys.argv[1])\n"
                            "f['T'].transform(psMat.scale(1.0, 0.8))\nf.generate(sys.argv[2])\n", tex["cmsy10"], redrawn],
                           capture_output=True, check=True, timeout=120)
            starts = []
            real = ownfont.tool.run
            def run(args, *a, **k):
                starts.append(os.path.basename(str(args[0])))
                return real(args, *a, **k)
            own = os.path.join(d, "own")
            with mock.patch.object(ownfont.tool, "run", run):
                maps = ownfont.same_name_maps(["CMR10", "CMSY10"], {"CMR10": tex["cmr10"], "CMSY10": redrawn}.get, own)
            self.assertEqual(starts.count("fontforge"), 1)
            self.assertRegex(maps, r"^\\pdfmapline\{=cmsy10 CMSY10 <\S+-CMSY10\.pfb\}$")
            files = sorted(re.sub(r"^S[0-9a-f]{10}-", "", f) for f in os.listdir(own))
            self.assertEqual(files, ["CMR10.pfb.none", "CMSY10.pfb"], "nothing else: no metrics left (.afm), no job file")
            with open(next(os.path.join(own, f) for f in os.listdir(own) if f.endswith("CMR10.pfb.none"))) as fh:
                self.assertIn("NONE", fh.read())
            two = os.path.join(d, "two")
            ownfont.same_name_fonts([(os.path.join(d, "missing.pfb"), tex["cmr10"], os.path.join(two, "A.pfb")),
                                     (redrawn, tex["cmsy10"], os.path.join(two, "B.pfb"))], two)
            self.assertEqual(sorted(os.listdir(two)), ["A.pfb.none", "B.pfb"])
            with open(os.path.join(two, "A.pfb.none")) as fh:
                self.assertIn("Traceback", fh.read())


class ScriptAsPrinted(unittest.TestCase):
    """\\mathscr set as the page prints it (pdfdrill-98's \\mathscr{A} on held-out2 lib:f0f0b38843de p2, rsfso's slanted
    RSFS; \\mathscr{X} on 1001850 p219, Euler Script): the judge's mathrsfs drew them upright RSFS"""

    def test_which(self):
        self.assertEqual(judge.script_preamble(["rsfs10-Slant_-400", "CMR10"]), [judge.SCR_RSFSO])
        self.assertEqual(judge.script_preamble(["NxnqtxQqtxgkCshmvyEUSM10", "Times-Roman"]), [judge.SCR_EUS])
        self.assertEqual(judge.script_preamble(["EUSM10", "rsfs10"]), [], "RSFS beside it: the page's \\mathscr is RSFS")
        self.assertEqual(judge.script_preamble(["rsfs10", "CMR10"]), [], "upright RSFS: mathrsfs, as before")

    def test_they_compile_after_mathrsfs_and_draw_the_page_fonts(self):
        for decl, font in ((judge.SCR_RSFSO, "rsfs10-Slant_-400"), (judge.SCR_EUS, "EUSM10")):
            with tempfile.TemporaryDirectory(prefix="test-scr-") as d:
                with open(os.path.join(d, "s.tex"), "w") as fh:
                    fh.write("\\documentclass{article}\\usepackage{amsmath,amssymb}\\usepackage{mathrsfs}" + decl
                             + "\\begin{document}$\\mathscr{A}$\\end{document}\n")
                r = subprocess.run(["pdflatex", "-interaction=nonstopmode", "s.tex"], cwd=d, capture_output=True,
                                   text=True)
                self.assertEqual(r.returncode, 0, r.stdout[-600:])
                fonts = subprocess.run(["pdffonts", os.path.join(d, "s.pdf")], capture_output=True, text=True).stdout
                self.assertIn(font, fonts)


class MatrixRows(unittest.TestCase):
    """a matrix's identical entries pair in their own rows (eqlists final-clean lib:c40541b7c020 p151: an 8x8 matrix of
    0 and 1, right by text, had 30 entries paired up to six rows off: its parentheses chained all rows into one band,
    and on a tie in pair count the x order, which crosses rows, was kept)"""

    @staticmethod
    def g(ch, x, y, h=10.0):
        return (ch, x, y, x, y - h, x + 5, y, "CMR10", 10.0)

    def test_a_tall_delimiter_does_not_join_the_rows(self):
        rows = [self.g("0", 20 + 15 * k, 20 + 20 * r) for r in range(3) for k in range(3)]
        paren = self.g("(", 5, 72, h=62)
        self.assertEqual([len(b) for b in judge.bands(rows + [paren])], [3, 4, 3], "the ( in the band of its centre")
        self.assertEqual(len(judge.bands(rows[:3] + [paren])), 1, "one row and a tall glyph: one band, as before")

    def test_rows_of_their_own_keep_their_bands(self):
        line = [self.g("a", 10, 20), self.g("b", 20, 20), self.g("c", 10, 50), self.g("d", 20, 50)]
        self.assertEqual([len(b) for b in judge.bands(line)], [2, 2])

    def test_a_tie_takes_the_order_that_keeps_rows(self):
        # x order interleaves the rows differently on the two sides: every pair crosses a row
        # in x order, as the judge passes them
        ca = sorted([self.g("0", 10, 20), self.g("0", 30, 20), self.g("0", 11, 40), self.g("0", 29, 40)],
                    key=lambda c: c[1])
        cb = sorted([self.g("0", 10.5, 20), self.g("0", 29.5, 20), self.g("0", 10.2, 40), self.g("0", 30.4, 40)],
                    key=lambda c: c[1])
        _, _, pairs, ua, ub, by_row = judge.choose_order(ca, cb)
        self.assertEqual((by_row, ua, ub), (1, [], []))
        self.assertTrue(all(a[2] == b[2] for a, b in pairs), [(a[2], b[2]) for a, b in pairs])
        _, _, pairs, *_ = judge.choose_order(ca, cb, rows_allowed=False)
        self.assertTrue(any(a[2] != b[2] for a, b in pairs), "the fixture: x order crosses rows")


class AlignedSpellings(unittest.TestCase):
    """two spellings of one character are one key to the line alignment: the page's U+22C5 and pdflatex's U+00B7 for
    \\cdot fell out of the pairing on both sides (held-out lib:4333fb33b38b p51, ours 3+3 unpaired)"""

    @staticmethod
    def glyphs(chars):
        return [(c, i, 0, 0, 0, 0, 0, "CMR10") for i, c in enumerate(chars)]

    def test_a_dot_pairs_across_spellings(self):
        # a replaced run of unequal length around the dot: "a⋅bc" against "a·b": the dot and a, b pair, c is extra
        ca, cb = self.glyphs(["a", "&#x22c5;", "b", "c"]), self.glyphs(["a", "&#xb7;", "b"])
        pairs, ua, ub = judge.sequence_pairs(ca, cb)
        self.assertIn(("&#x22c5;", "&#xb7;"), [(p[0][0], p[1][0]) for p in pairs])
        self.assertEqual(([u[0] for u in ua], ub), (["c"], []))
        mu = judge.sequence_pairs(self.glyphs(["&#x3bc;", "x"]), self.glyphs(["&#xb5;"]))[0]
        self.assertEqual([(p[0][0], p[1][0]) for p in mu], [("&#x3bc;", "&#xb5;")])

    def test_another_character_is_still_another(self):
        # an unequal replaced run of other characters stays unpaired, as before
        ca, cb = self.glyphs(["a", "&#x22c5;", "&#x22c5;", "b"]), self.glyphs(["a", "x", "b"])
        pairs, ua, ub = judge.sequence_pairs(ca, cb)
        self.assertEqual(([u[0] for u in ua], [u[0] for u in ub]), (["&#x22c5;", "&#x22c5;"], ["x"]))
        self.assertEqual(judge.aligned("&#x2013;"), judge.aligned("-"))
        self.assertNotEqual(judge.aligned("a"), judge.aligned("b"))


class OwnFaceIsMeasured(unittest.TestCase):
    """a face TeX cannot set (UNSETTABLE) that the page's own program sets is measured: held-out
    lib:434944130896 p5, Times New Roman by its own program, let 70 of 227 planted wrong letters go uncharged"""

    def test_both_sides(self):
        res = collections.Counter()
        self.assertEqual(judge.count(res, "a", "k", "-", "-", "ABCDEF+TimesNewRomanPSMT", True, 0.0), "u")
        self.assertEqual((res["undecided"], res["unmeasurable"], res["glyph"]), (1, 1, 0))
        self.assertEqual(judge.count(res, "a", "a", "-", "-", "ABCDEF+TimesNewRomanPSMT", True, 0.0), "-")
        self.assertEqual((res["undecided"], res["unmeasurable"], res["glyph"]), (1, 2, 0))
        res = collections.Counter()
        self.assertEqual(judge.count(res, "a", "k", "-", "-", "ABCDEF+TimesNewRomanPSMT", True, 0.0, own=True), "g")
        self.assertEqual((res["unmeasurable"], res["glyph"]), (0, 1))
        self.assertEqual(judge.count(res, "a", "a", "-", "-", "TimesNewRomanPSMT", False, 0.0, own=True), "-")
        self.assertEqual(res["glyph"], 1, "an agreeing pair stays no finding")

    def test_only_a_glyph_from_the_own_program_is_own(self):
        # \\mathrm{K} in maths on a Times Ten page: TeX's maths roman against the page's own Times Ten, two designs
        # (held-out lib:7e9f02b4f39f p287 at 7055e8b, MathPix 3/4 -> 2/4 formulas exact)
        for name in ("O1a2b3c-Regular", "ABCDEF+O1a2b3c-BoldItalic", "Of62538-MonoRegular"):
            self.assertTrue(judge.OWN_TAG.match(name.split("+")[-1]), name)
        for name in ("CMR10", "NimbusRomNo9L-Regu", "TimesTen-Roman", "Optima-Bold", "OT1cmr"):
            self.assertFalse(judge.OWN_TAG.match(name), name)


@unittest.skipUnless(all(shutil.which(t) for t in ("fontforge", "afm2tfm", "tftopl", "kpsewhich")),
                     "needs fontforge, afm2tfm, tftopl")
class OwnFontCidSubset(unittest.TestCase):
    """a CID subset (Identity-H) has no cmap: its glyphs are glyph5, glyph6, ..., none is in T1's encoding, and no
    TFM came of it (held-out DE102006022948B4 p1: ArialUnicodeMS, the whole text, in a stand-in)"""

    def test_the_traces_names_make_the_font(self):
        pfb = subprocess.run(["kpsewhich", "qhvr.pfb"], capture_output=True, text=True).stdout.strip()
        if not pfb:
            self.skipTest("TeX Gyre Heros not installed")
        with tempfile.TemporaryDirectory(prefix="test-own-cid-") as d:
            ttf = os.path.join(d, "cid.ttf")
            # a TrueType with no Unicode and no glyph names, as a PDF's CID subset is; it prints glyph id -> letter
            script = ("import fontforge, sys, json\n"
                      "f = fontforge.open(sys.argv[1])\n"
                      "keep = set('Annahmegilt')\n"
                      "f.selection.none()\n"
                      "for g in f.glyphs():\n"
                      "    if g.unicode > 0 and chr(g.unicode) in keep: f.selection.select(('more',), g.glyphname)\n"
                      "f.selection.invert(); f.clear(); f.selection.none()\n"
                      "f.generate(sys.argv[2], flags=('omit-instructions',))\n"
                      "t = fontforge.open(sys.argv[2])\n"
                      "print(json.dumps({g.originalgid: g.unicode for g in t.glyphs() if g.unicode > 0}))\n"
                      "for g in list(t.glyphs()):\n"
                      "    if g.glyphname != '.notdef': g.glyphname = 'glyph%d' % g.originalgid\n"
                      "    g.unicode = -1\n"
                      "t.encoding = 'Original'\n"
                      "t.generate(sys.argv[2], flags=('omit-instructions',))\n")
            out = subprocess.run(["fontforge", "-quiet", "-lang=py", "-c", script, pfb, ttf],
                                 capture_output=True, text=True, timeout=120)
            gids = {int(k): v for k, v in json.loads(out.stdout.strip().splitlines()[-1]).items()}
            self.assertEqual(sorted(chr(u) for u in gids.values()), sorted(set("Annahmegilt")))
            self.assertIsNone(ownfont.make(ttf, "", False, os.path.join(d, "none")), "no names: no TFM, as before")
            tag = ownfont.make(ttf, "", False, os.path.join(d, "named"), None, gids)
            self.assertIsNotNone(tag)
            # a glyph drawn from it is the page's own design: judge.OWN_TAG knows it by the name make gives it
            self.assertTrue(judge.OWN_TAG.match(tag), tag)
            afm = open(ownfont.TFM[tag][:-4] + ".afm", encoding="latin-1").read()
            for n in ("A", "n", "a", "h", "m", "e", "g", "i", "l", "t"):
                self.assertRegex(afm, r"\bN %s ;" % n)


@unittest.skipUnless(all(shutil.which(t) for t in ("fontforge", "afm2tfm", "tftopl", "kpsewhich")),
                     "needs fontforge, afm2tfm, tftopl")
class OwnFontSubsets(unittest.TestCase):
    """a face embedded as several subsets is made from all of them (held-out lib:a5bfafbb1e44 p8: eight CharisSIL
    subsets, one name in the glyph table; the largest stood for all and lacked the others' letters)"""

    def test_the_subsets_are_merged(self):
        pfb = subprocess.run(["kpsewhich", "qhvr.pfb"], capture_output=True, text=True).stdout.strip()
        if not pfb:
            self.skipTest("TeX Gyre Heros not installed")
        with tempfile.TemporaryDirectory(prefix="test-own-subsets-") as d:
            cut = ("import fontforge, sys\nf = fontforge.open(sys.argv[1])\nkeep = set(sys.argv[3])\n"
                   "f.selection.none()\n"
                   "for g in f.glyphs():\n"
                   "    if g.unicode > 0 and chr(g.unicode) in keep: f.selection.select(('more',), g.glyphname)\n"
                   "f.selection.invert(); f.clear()\nf.generate(sys.argv[2])\n")
            one, two = os.path.join(d, "one.ttf"), os.path.join(d, "two.ttf")
            for path, letters in ((one, "Anale"), (two, "hmgit")):
                subprocess.run(["fontforge", "-quiet", "-lang=py", "-c", cut, pfb, path, letters],
                               capture_output=True, timeout=120, check=True)
            names = lambda tag, cache: set(re.findall(r"\bN (\S+) ;", open(ownfont.TFM[tag][:-4] + ".afm",
                                                                                encoding="latin-1").read()))
            alone = ownfont.make(one, "", False, os.path.join(d, "alone"))
            self.assertTrue({"A", "n", "a", "l", "e"} <= names(alone, os.path.join(d, "alone")))
            self.assertFalse({"h", "m"} & names(alone, os.path.join(d, "alone")), "the fixture: one subset alone")
            merged = ownfont.make(one, "", False, os.path.join(d, "merged"), None, None, [(two, None)])
            self.assertTrue({"A", "n", "h", "m", "g", "i", "t"} <= names(merged, os.path.join(d, "merged")))
            self.assertNotEqual(alone, merged, "another program, another tag")

    def test_the_subsets_are_found_by_file(self):
        with tempfile.TemporaryDirectory(prefix="test-own-subsets-") as d:
            for f in ("font-0099-GEAJXH+CharisSIL.ttf", "font-0109-QFHAQS+CharisSIL.ttf",
                      "font-0100-BDGUST+CharisSIL-Italic.ttf", "font-0037.pfa"):
                open(os.path.join(d, f), "w").close()
            got = judge.subsets_of(d)("CharisSIL")
            self.assertEqual([fn for _, fn in got], ["GEAJXH+CharisSIL", "QFHAQS+CharisSIL"])
            self.assertEqual(judge.subsets_of(d)("Nothing"), [])
            self.assertEqual(judge.subsets_of(None)("CharisSIL"), [])


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS + ("fontforge", "afm2tfm")), "needs fontforge, afm2tfm")
class JudgeOwnSecondFamily(JudgeOwnFonts):
    """a page in two families of its own (newpx Pagella body; lines in a sans TeX has no copy of, TeX Gyre Heros
    renamed InkTestSans as a Formata or an Arial is): those lines in it, a reading's \\textsf there in it too, and
    \\textrm or \\textbf there still another face"""
    HEAD = "Die Annahme gilt, und wir finden Effizienz und Wurzel."

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-own2-")
        d = cls.tmp.name
        heros = subprocess.run(["kpsewhich", "qhvr.pfb"], capture_output=True, text=True).stdout.strip()
        subprocess.run(["fontforge", "-quiet", "-lang=py", "-c",
                        "import fontforge, sys\nf = fontforge.open(sys.argv[1])\n"
                        "f.fontname = 'InkTestSans-Regular'; f.familyname = f.fullname = 'InkTestSans'\n"
                        "f.generate(sys.argv[2], flags=('afm',))\n", heros, os.path.join(d, "inktestsans.pfb")],
                       capture_output=True, check=True, timeout=120)
        enc, ename = ownfont.enc()
        subprocess.run(["afm2tfm", "inktestsans.afm", "-T", enc, "inktestsans.tfm"], cwd=d, capture_output=True,
                       check=True)
        with open(os.path.join(d, "page.tex"), "w") as fh:
            fh.write("\\documentclass[10pt]{article}\\usepackage[T1]{fontenc}\\usepackage{newpxtext}"
                     "\\pdfmapline{+inktestsans InkTestSans-Regular \" %s ReEncodeFont \" <%s <inktestsans.pfb}"
                     "\\DeclareFontFamily{T1}{its}{}\\DeclareFontShape{T1}{its}{m}{n}{<-> inktestsans}{}"
                     "\\pagestyle{empty}\\begin{document}\\noindent " % (ename, enc) + cls.BODY + "\\par\\noindent "
                     + cls.BODY + "\\par\\noindent " + cls.BODY + "\\par\\noindent{\\fontfamily{its}\\selectfont "
                     + cls.HEAD + "}\\par\\noindent{\\fontfamily{its}\\selectfont " + cls.HEAD + "}\\end{document}\n")
        subprocess.run(["pdflatex", "-interaction=nonstopmode", "page.tex"], cwd=d, capture_output=True, check=True)
        cls.pdf = os.path.join(d, "page.pdf")
        x = subprocess.run(["pdftotext", "-bbox-layout", cls.pdf, "-"], capture_output=True, text=True, check=True).stdout
        cls.boxes = [tuple(float(v) for v in m) for m in LINE_BOX.findall(x)]

    def heros(self, out):
        """the glyph findings on the two Heros lines"""
        return sum(1 for ln in out.splitlines() if ln.startswith("G ") and ln.split()[1] in ("L3", "L4")
                   and ln.split()[-1] == "g")

    def test_the_fixture(self):
        self.assertEqual(len(self.boxes), 5)
        self.assertEqual(judge.font_preamble(self.pdf, 1)[0], "palatino")

    def test_a_right_reading_pairs_with_the_pages_own_faces(self):
        res, out = self.run_judge("own", [self.BODY] * 3 + [self.HEAD] * 2)
        tex = open(os.path.join(self.tmp.name, "own", "w", "lines.tex")).read()
        self.assertIn("\\fontfamily{%s2}" % ownfont.FAMILY, tex, "the Heros lines in the second own family")
        self.assertIn("InkTestSans", re.search(r"^# page .*$", out, re.M)[0])
        self.assertLessEqual(self.heros(out), 2, [l for l in out.splitlines() if l.startswith("G L3")])
        self.assertEqual(res["style"], 0)

    def test_textsf_on_a_sans_line_stays_in_its_family(self):
        _, rout = self.run_judge("plain2", [self.BODY] * 3 + [self.HEAD] * 2)
        _, out = self.run_judge("sf2", [self.BODY] * 3 + ["\\textsf{%s}" % self.HEAD] * 2)
        self.assertLessEqual(self.heros(out), self.heros(rout) + 2)

    def test_another_kind_of_face_is_still_charged(self):
        right, rout = self.run_judge("plain3", [self.BODY] * 3 + [self.HEAD] * 2)
        _, out = self.run_judge("rm3", [self.BODY] * 3 + ["\\textrm{%s}" % self.HEAD] * 2)
        self.assertGreater(self.heros(out), self.heros(rout) + 20, "Pagella where the page prints the sans")
        bf, _ = self.run_judge("bf3", [self.BODY] * 3 + ["\\textbf{%s}" % self.HEAD] * 2)
        self.assertGreater(bf["glyph"] + bf["style"], right["glyph"] + right["style"] + 20)

    def test_a_tex_font_is_no_further_family(self):
        # the TeX tree's maths and symbol fonts (Rpxmi, txsys) became families, and maths lines were set in them
        # (held-out lib:8ca48a6a4709 p130 at a76b10c): only a font TeX has no copy of is one
        counts = collections.Counter({"TeXGyrePagellaX-Regular": 900, "Rpxmi": 300, "InkTestSans-Regular": 100})
        files = {"TeXGyrePagellaX-Regular": subprocess.run(["kpsewhich", "TeXGyrePagellaX-Regular.pfb"],
                                                            capture_output=True, text=True).stdout.strip()
                 or subprocess.run(["kpsewhich", "texgyrepagella-regular.pfb"], capture_output=True,
                                   text=True).stdout.strip(),
                 "Rpxmi": subprocess.run(["kpsewhich", "rpxmi.pfb"], capture_output=True, text=True).stdout.strip(),
                 "InkTestSans-Regular": os.path.join(self.tmp.name, "inktestsans.pfb")}
        if not all(files.values()):
            self.skipTest("pxfonts or TeX Gyre not installed")
        _, fams = ownfont.preamble(counts, files.get, judge.style, judge.MATHFONT, False, "pplx",
                                   os.path.join(self.tmp.name, "pre"))
        self.assertIn("InkTestSans-Regular", fams)
        self.assertNotIn("Rpxmi", fams)

    test_f_ligatures_are_written_where_the_program_has_them = None


class JudgeStandInFaces(unittest.TestCase):
    """in a face TeX cannot set, the stand-in's missing maths mark is no style finding; a lost italic still is"""

    def test_txfonts_typewriter_is_mono(self):
        # txfonts' txtt and txbtt and newtx's t1xtt carry no size digit (pdfdrill-51; coordinator, 2026-12-02):
        # heldout2 p1272-beyer p6's code, set right in \\texttt, was charged as a face difference
        self.assertEqual([judge.style(n) for n in ("ABCDEF+txtt", "txbtt", "t1xtt", "CMTT10", "txsys")],
                         ["m", "mb", "m", "m", ""])

    def test_mathtime_letters_and_symbols(self):
        self.assertEqual(judge.finding("u", "u", "xi", "i", 1), "", "MTMI u against mathptmx's u")
        self.assertEqual(judge.finding("+", "+", "x", "-", 1), "", "MTSY + against StandardSymL's +")
        self.assertEqual(judge.finding("u", "u", "xi", "-", 1), "style", "an upright u for the page's italic")
        self.assertEqual(judge.finding("u", "u", "xi", "i", 0), "style", "a settable face: as before")


class JudgeBarsOnInk(unittest.TestCase):
    """a rendered | the page has as a drawn stroke pairs as rules do (lib:2ffb2566c9f4 p78); no stroke, or a block
    wider than a stroke, does not"""
    W, H = 200, 200

    def page(self, x0, x1, y0=40, y1=120):
        ab = bytearray([255]) * (self.W * self.H)
        for y in range(y0, y1):
            for x in range(x0, x1):
                ab[y * self.W + x] = 0
        return (self.W, self.H, bytes(ab), None)

    def bar(self):
        s = judge.S                                  # a | at x 98-102, y 42-118 (400 grid), in pt
        return ("|", 0, 0, 98 / s, 42 / s, 102 / s, 118 / s, "CMSY10", 10)

    def test_a_drawn_stroke_pairs(self):
        self.assertTrue(judge.bar_on_ink(self.page(102, 105), self.bar()), "a 3 px stroke beside it")

    def test_no_stroke_or_a_block_does_not(self):
        self.assertFalse(judge.bar_on_ink(self.page(0, 0), self.bar()), "nothing there")
        self.assertFalse(judge.bar_on_ink(self.page(90, 115), self.bar()), "a 25 px block is no stroke")
        self.assertFalse(judge.bar_on_ink(self.page(102, 105, 40, 60), self.bar()), "a stroke a quarter its height")


class JudgeTwins(unittest.TestCase):
    """two different characters, where the page's glyph name confirms its own, are judged at TWIN_THRESHOLD, and count
    in a face TeX cannot set too (planted errors: - -> + missed 64 of 70 at 7 pt, e -> c in Myriad, Optima)"""

    def test_trusted_only(self):
        self.assertTrue(judge.twin_strict("&#x2212;", "+", "minus"))
        self.assertTrue(judge.twin_strict("e", "c", "e"))
        self.assertFalse(judge.twin_strict("!", "&#x2192;", "arrowright"), "the page's text layer misnames its arrow")
        self.assertFalse(judge.twin_strict("&#xfffd;", ")", "g12"), "an unknown character")
        self.assertFalse(judge.twin_strict("-", "&#x2010;", "hyphen"), "one character's spellings")
        self.assertFalse(judge.twin_strict("&#x2011;", "-", "uni2011"), "one character's spellings")
        # dashes of another length are other characters (held-out lib:382635c9325b p3: a planted en dash for the
        # page's hyphen, xor 22 solid 6, passed at THRESHOLD)
        self.assertTrue(judge.twin_strict("-", "&#x2013;", "hyphen"))
        self.assertTrue(judge.twin_strict("&#x2013;", "-", "endash"))
        self.assertTrue(judge.twin_strict("&#x2013;", "&#x2212;", "endash"))
        self.assertTrue(judge.twin_strict("&#x2014;", "&#x2013;", "emdash"))
        self.assertFalse(judge.twin_strict("-", "&#x2013;", "uni2212"), "the page's name says another character")
        self.assertFalse(judge.twin_strict("&#x201c;", '"', "quotedblleft"), "the other classes stay spellings")
        self.assertFalse(judge.twin_strict("&#x3bc;", "&#xb5;", "mu"), "the other classes stay spellings")
        self.assertFalse(judge.twin_strict("e", "e", "e"))

    def test_the_stricter_threshold(self):
        self.assertTrue(judge.glyph_flag(4, None, "&#x2212;", "+", strict=True))
        self.assertFalse(judge.glyph_flag(4, None, "&#x2212;", "+", strict=False))
        self.assertFalse(judge.glyph_flag(1, None, "&#x2212;", "+", strict=True))

    def test_an_unsettable_face_counts_a_trusted_other_character(self):
        self.assertEqual(judge.finding("e", "c", "b", "b", 1, trusted=True), "glyph")
        self.assertEqual(judge.finding("e", "c", "b", "b", 1, trusted=False), "undecided")


class JudgeFreeFaces(unittest.TestCase):
    """held-out pages that were FONT_UNMAPPED (census 2026-12-01): faces of the same design free in TeX Live, an
    OpenType maths font, pdfTeX's PK bitmap fonts by their F<n> names"""

    def page(self, d, body, pre=""):
        with open(os.path.join(d, "p.tex"), "w") as fh:
            fh.write("\\documentclass{article}" + pre + "\\pagestyle{empty}\\begin{document}" + body + "\\end{document}\n")
        subprocess.run(["pdflatex", "-interaction=nonstopmode", "p.tex"], cwd=d, capture_output=True, check=True)
        return os.path.join(d, "p.pdf")

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_free_faces_are_families(self):
        text = "Die Funktionenfolge konvergiert gleichm\\\"a\\ss ig gegen die Grenzfunktion. " * 4
        for pre, fam in (("\\usepackage{DejaVuSerif}", "dejavuserif"), ("\\usepackage[default]{sourcesanspro}", "sourcesanspro"),
                         ("\\usepackage[sfdefault,type1]{noto-sans}", "notosans"), ("", "cm")):
            with tempfile.TemporaryDirectory(prefix="test-judge-face-") as d:
                got, _ = judge.font_preamble(self.page(d, text, "\\usepackage[T1]{fontenc}" + pre), 1)
                self.assertEqual(got, fam, pre)

    def test_metric_twins_of_another_design_are_not_families(self):
        for name in ("LiberationSans", "KaTeX_Main-Regular", "Cambria", "Caladea-Regular"):
            self.assertFalse(any(re.search(r, name) for r, _, _ in judge.FAMILIES), name)

    def test_pdftex_bitmap_fonts_are_nameless(self):
        self.assertTrue(judge.TYPE3_NAMELESS.fullmatch("F28"))
        self.assertTrue(judge.TYPE3_NAMELESS.fullmatch("Type3 (106 0 R)"))
        self.assertFalse(judge.TYPE3_NAMELESS.fullmatch("F28-Bold"))
        self.assertFalse(judge.TYPE3_NAMELESS.fullmatch("CMR10"))

    def chars(self, maths_size):
        # Chats-5 p6's sizes: text 11.02 bp, LatinModernMath 13.19 (unicode-math scales it)
        text = [("a", 0, 0, 0, 0, 0, 0, "DejaVuSerif", 11.017641)] * 40
        maths = [("x", 0, 0, 0, 0, 0, 0, "ABCDEF+LatinModernMath-Regular", maths_size)] * 12
        return text + maths

    def test_scaled_opentype_maths_is_set_at_its_own_size(self):
        got = judge.math_sizes(self.chars(13.188))
        m = re.match(r"\\DeclareMathSizes\{([\d.]+)\}\{([\d.]+)\}\{([\d.]+)\}\{([\d.]+)\}", got)
        self.assertIsNotNone(m, got)
        self.assertIn(r"\DeclareSymbolFont{letters}{OML}{lmfm}{m}{it}", got, "and Latin Modern's three designs")
        self.assertAlmostEqual(float(m[2]) / float(m[1]), 13.188 / 11.017641, delta=0.01)
        self.assertAlmostEqual(float(m[3]) / float(m[2]), 0.7, delta=0.01)

    def test_a_figures_opentype_maths_does_not_size_a_cm_page(self):
        """eqlists 2112.06360 p7: a TikZ figure's TeXGyreBonumMath at 12.33 bp (scaled 3.08) on a page of CMMI10
        formulas set them in Latin Modern at 12.38 pt, all 62 glyphs flagged; the page's maths is its CMMI's"""
        text = [("a", 0, 0, 0, 0, 0, 0, "CMR10", 9.9626)] * 400
        cmmi = [("t", 0, 0, 0, 0, 0, 0, "CMMI10", 9.9626)] * 89 + [("1", 0, 0, 0, 0, 0, 0, "CMR7", 6.9738)] * 37
        fig = [("A", 0, 0, 0, 0, 0, 0, "DTOXWP+TeXGyreBonumMath-Regular", 12.33)] * 15
        got = judge.math_sizes(text + cmmi + fig)
        self.assertNotIn("lmfm", got)
        self.assertNotIn("{12.", got)
        # the other side: the same figure on a page with no classic maths letters is an OpenType maths page
        self.assertIn("lmfm", judge.math_sizes(text + fig))

    def test_opentype_maths_at_text_size_changes_nothing(self):
        self.assertEqual(judge.math_sizes(self.chars(11.017641)), "")

    def test_mathpazos_scaled_cm_casts_no_size_vote(self):
        # mathpazo draws cmr10, cmmi10, cmsy10 at 1.042 (eqlists 2004.05631v1: CMSY10 and CMR10 at 10.38 bp beside
        # Palladio at 9.96; the lines were set at 10.38). Elsewhere CM votes as before
        ac = ([("x", 0, 0, 0, 0, 0, 0, "URWPalladioL-Ital", 9.9626)] * 4
              + [("=", 0, 0, 0, 0, 0, 0, "AB+CMR10", 10.3811)] * 5 + [("-", 0, 0, 0, 0, 0, 0, "CMSY10", 10.3811)] * 3)
        voters, _ = judge.size_voters(ac, pazo=True)
        self.assertEqual(voters, [True] * 4 + [False] * 8)
        self.assertEqual(judge.vote_size([c[8] for c, v in zip(ac, voters) if v], True), 9.9626)
        voters, _ = judge.size_voters(ac)
        self.assertEqual(voters, [True] * 12)

    def test_mathpazos_display_operators_cast_no_size_vote(self):
        # mathpazo's OMX font draws the display \sum from PazoMath at 1.4 (outside arxiv.2004.05631v1 p85: two \sum
        # at 13.948 bp, Palladio at 9.963 with scripts at 7.572; the line was set at 13.948, ratio 1.40). Its other
        # PazoMath glyphs vote, and a page that is not mathpazo's counts the \sum as before
        ac = ([("x", 0, 0, 0, 0, 0, 0, "URWPalladioL-Roma", 9.9626)] * 12
              + [("a", 0, 0, 0, 0, 0, 0, "URWPalladioL-Ital", 7.5716)] * 6
              + [("&#x2211;", 0, 0, 0, 0, 0, 0, "AB+PazoMath", 13.948)] * 2
              + [("&#x3c8;", 0, 0, 0, 0, 0, 0, "PazoMath-Italic", 9.9626)]
              + [("&#x393;", 0, 0, 0, 0, 0, 0, "PazoMath", 9.9626)])
        voters, _ = judge.size_voters(ac, pazo=True)
        self.assertEqual(voters, [True] * 18 + [False] * 2 + [True] * 2)
        self.assertEqual(judge.vote_size([c[8] for c, v in zip(ac, voters) if v], True), 9.9626)
        voters, _ = judge.size_voters(ac)
        self.assertEqual(voters, [True] * 22)
        self.assertEqual(judge.vote_size([c[8] for c, v in zip(ac, voters) if v], True), 13.948)

    def test_mathptmxs_display_operators_cast_no_size_vote(self):
        # mathptmx's OMX font draws the display \sum from Symbol at 1.44 (outside arxiv.1206.0238 p2, m_{pq} =
        # \sum_x \sum_y x^p y^q f(x, y): 10 glyphs at 9.963 bp, 6 Times scripts at 7.372, two \sum in StandardSymL at
        # 14.346; the line was set at 14.346, ratio 1.44, 18 glyph findings). Symbol's other glyphs vote, and its
        # slanted Greek is no upright Symbol
        ac = ([("x", 0, 0, 0, 0, 0, 0, "NimbusRomNo9L-ReguItal", 9.9626)] * 6
              + [("=", 0, 0, 0, 0, 0, 0, "CMR10", 9.9626)] * 3 + [(",", 0, 0, 0, 0, 0, 0, "CMMI10", 9.9626)]
              + [("p", 0, 0, 0, 0, 0, 0, "NimbusRomNo9L-ReguItal", 7.3723)] * 6
              + [("&#x2211;", 0, 0, 0, 0, 0, 0, "AB+StandardSymL", 14.3462)] * 2
              + [("&#x220f;", 0, 0, 0, 0, 0, 0, "Symbol", 14.3462)]
              + [("&#x2211;", 0, 0, 0, 0, 0, 0, "StandardSymL-Slant_167", 14.3462)]
              + [("&#x393;", 0, 0, 0, 0, 0, 0, "StandardSymL", 9.9626)])
        voters, _ = judge.size_voters(ac)
        self.assertEqual(voters, [True] * 16 + [False] * 3 + [True] * 2)
        self.assertEqual(judge.vote_size([c[8] for c, v in zip(ac[:18], voters) if v], True), 9.9626)
        self.assertEqual(judge.vote_size([c[8] for c in ac[:18]], True), 14.3462)    # as the line was set

    def test_opentype_maths_casts_no_size_vote(self):
        voters, _ = judge.size_voters(self.chars(13.188))
        self.assertEqual(sum(voters), 40)


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class JudgeFlatRegion(unittest.TestCase):
    """A reading line whose region has height 0 holds no page glyph and is judged empty: a reader's fault
    (lib:d68e0271bd4d p334: 9 lone en dashes). It is counted apart, as lines_flat, and no score changes."""

    def test_a_flat_region_is_counted_apart(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-flat-") as d:
            line = "The mean value of the sample, and 70\\% of it."
            res, _ = _accent_case(d, "ok", line, "The mean value of the sample, and 70% of it.")
            self.assertEqual((res["lines_empty"], res["lines_flat"]), (0, 0))
            lj = os.path.join(d, "ok", "r.lines.json")
            with open(lj) as fh:
                doc = json.load(fh)
            doc["pages"][0]["lines"][0]["region"]["height"] = 0
            flat = os.path.join(d, "flat.lines.json")
            with open(flat, "w") as fh:
                json.dump(doc, fh)
            os.makedirs(os.path.join(d, "fw"))
            out = io.StringIO()
            res = judge.judge(os.path.join(d, "ok", "page.pdf"), 1, flat, os.path.join(d, "fw"), out=out)
            self.assertEqual((res["lines_empty"], res["lines_flat"]), (1, 1))
            self.assertIn("lines_flat 1", out.getvalue())
            j1 = next(ln for ln in out.getvalue().splitlines() if ln.startswith("JUDGE1 ")).split()[1:]
            j1 = {j1[k]: int(j1[k + 1]) for k in range(0, len(j1), 2)}
            self.assertEqual(j1["a_unpaired"], j1["a_glyphs"], "its page glyphs stay unpaired, as before")
            self.assertGreater(j1["a_glyphs"], 30)


class SameTexFont(unittest.TestCase):
    """ownfont.same_tex_font reads a copy's FontName before parsing it whole: another font costs no decryption, and a
    copy whose name agrees is still parsed, so a broken one is refused as before"""

    def setUp(self):
        from tests.test_type1 import as_pfb, build
        self.d = tempfile.mkdtemp(prefix="test-same-tex-font-", dir=os.environ.get("TMPDIR"))
        self.addCleanup(shutil.rmtree, self.d)
        self.good = os.path.join(self.d, "good.pfb")
        with open(self.good, "wb") as fh:
            fh.write(as_pfb(*build()))
        self.broken = os.path.join(self.d, "broken.pfb")
        with open(self.broken, "wb") as fh:
            fh.write(as_pfb(*build(charstrings_section=False)))

    def ask(self, name, path):
        from inkdrill import type1
        calls = []
        real = type1.parse
        with mock.patch.object(setter, "tex_type1", return_value=path), \
                mock.patch.object(type1, "parse", side_effect=lambda *a, **k: calls.append(1) or real(*a, **k)):
            return ownfont.same_tex_font(name), len(calls)

    def test_another_font_is_not_parsed(self):
        self.assertEqual(self.ask("ABCDEF+OtherFont", self.good), (None, 0))

    def test_the_same_font_is_parsed_and_found(self):
        self.assertEqual(self.ask("ABCDEF+TestFont", self.good), (self.good, 1))
        self.assertEqual(self.ask("TestFont2", self.good), (self.good, 1), "a trailing number off the page name")

    def test_a_broken_copy_of_the_same_name_is_refused(self):
        self.assertEqual(self.ask("TestFont", self.broken), (None, 1))


class ReadFace(unittest.TestCase):
    """`F L<i> <A char> <B font> <B size / A size>` after each flagged pair (read_face, 2026-12-23): a script read as a
    base letter is the size ratio of the two scripts' levels; an unflagged pair has no F line"""

    def test_the_line(self):
        self.assertEqual(judge.read_face(3, "n", "ABCDEF+CMMI10", 7.0, 10.0), "F L3 n ABCDEF+CMMI10 1.429")
        self.assertEqual(judge.read_face(0, "n", "", 0.0, 10.0), "F L0 n - -")

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_a_script_read_as_a_base_letter(self):
        for route in ("glyph", "render"):
            with self.subTest(route=route):
                self.script(route)

    def script(self, route):
        with tempfile.TemporaryDirectory(prefix="test-judge-readface-", dir=os.environ.get("TMPDIR")) as d:
            res, out = _accent_case(d, "s", "We have $a^{n}$ there.", "We have \\(a n\\) there.", route=route,
                                    typ="math")
        rows = [ln.split() for ln in out]
        flagged = [(r[1], r[2]) for r in rows if r[0] == "G" and r[8] == "1"]
        faces = [r for r in rows if r[0] == "F"]
        self.assertIn(("L0", "n"), flagged, out)
        self.assertEqual([(r[1], r[2]) for r in faces], flagged, "one F line per flagged pair, none for the others")
        n = next(r for r in faces if r[2] == "n")
        self.assertIn("CMMI10", n[3])
        self.assertAlmostEqual(float(n[4]), 10 / 7, delta=0.02)
        g = [k for k, r in enumerate(rows) if r[0] == "G" and r[2] == "n"][0]
        self.assertEqual(rows[g + 1 + sum(1 for r in rows[g + 1:g + 3] if r[0] in ("H", "E"))][0], "F", "after its G, H and E")


class SameDesign(unittest.TestCase):
    """a flagged pair of one character and style in two programs of one design (same_design) is undecided, not the
    reading's glyph finding (2026-12-23); an unflagged one and another character are counted as before"""

    def test_two_programs_of_one_design(self):
        for a, b in (("CMR10", "SFRM1000"), ("ABCDEF+CMR10", "SFRM1000"), ("Times-Italic", "NimbusRomNo9L-ReguItal"),
                     ("KhnwyxTimes-Roman", "NimbusRomNo9L-Regu"), ("Arial", "NimbusSanL-Regu"),
                     ("CMSSBX10", "SFSX1000"), ("LinLibertineO", "LinLibertineT")):
            self.assertTrue(judge.same_design(a, b), (a, b))
        self.assertTrue(judge.same_design("CMR10", "SFRM1000", 9.96, 9.96))
        self.assertTrue(judge.same_design("CMR10", "SFRM1000", 10.0, 10.9), "within SAME_SIZE")
        self.assertFalse(judge.same_design("CMR10", "SFRM1000", 10.0, 11.2), "a size the reading got wrong")
        self.assertFalse(judge.same_design("CMR10", "SFRM1000", 10.0, 0.0), "a size not known on one side")

    def test_one_program_or_two_designs(self):
        for a, b in (("CMR10", "CMR10"), ("DlgbwdCMR10", "CMR10"), ("CMSS8", "SFRM0800"), ("NimbusRomNo9L-Regu", "CMR9"),
                     ("NimbusRomNo9L-Medi", "NimbusRomNo9L-Regu"), ("NimbusSanL-Regu", "URWBookmanL-Ligh"),
                     ("TimesNewRomanPSMT", "Obc0f26-Regular")):
            self.assertFalse(judge.same_design(a, b), (a, b))

    def test_count(self):
        def one(t, tb, sa, sb, flag, design):
            res = collections.Counter()
            return judge.count(res, t, tb, sa, sb, "CMR10", flag, 0.0, design=design), res["undecided"], res["glyph"]
        self.assertEqual(one("a", "a", "-", "-", True, True), ("u", 1, 0))
        self.assertEqual(one("a", "a", "-", "-", True, False), ("g", 0, 1))
        self.assertEqual(one("a", "b", "-", "-", True, True), ("g", 0, 1), "another character is the reading's")
        self.assertEqual(one("a", "a", "-", "-", False, True), ("-", 0, 0), "measured and agreed")
        self.assertEqual(one("a", "a", "b", "-", True, True)[0], "s", "a style finding stays one")
        res = collections.Counter()
        self.assertEqual(judge.count(res, "a", "a", "xi", "-", "CMMI10", True, 0.0, maths=True, design=True), "g",
                         "a maths letter in the wrong face is the reading's (S2), whatever the programs")

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_the_judge_asks_it_for_every_pair(self):
        for route in ("glyph", "render"):
            with self.subTest(route=route), mock.patch.object(judge, "same_design", return_value=True), \
                    tempfile.TemporaryDirectory(prefix="test-judge-design-", dir=os.environ.get("TMPDIR")) as d:
                res, out = _accent_case(d, "s", "We have $a^{n}$ there.", "We have \\(a n\\) there.", route=route,
                                        typ="math")
                n = [ln.split() for ln in out if ln.startswith("G L0 n ")]
                self.assertEqual([r[17] for r in n], ["u"], out)


class SetterLineFonts(unittest.TestCase):
    """the setter sets each line in its own font's family on every page, not only on an unmapped one (2026-12-23,
    coordinator; constructed: the held-out fault is counts only). A Helvetica page (family helvetica by its mapped
    glyphs) whose most traced regular font is URW Bookman set every right Helvetica line in Bookman (MathPix: 699
    glyph findings, NimbusSanL-Regu -> URWBookmanL-Ligh on one page); its Bookman headings were set in Helvetica"""
    PRE = ("\\usepackage[T1]{fontenc}\\usepackage[margin=2.5cm]{geometry}\n"
           "\\usepackage{helvet}\\renewcommand{\\familydefault}{\\sfdefault}\n")
    BK = "{\\fontfamily{pbk}\\selectfont %s}"

    def judge_page(self, page_lines, read_lines):
        with tempfile.TemporaryDirectory(prefix="test-judge-linefonts-", dir=os.environ.get("TMPDIR")) as d:
            with open(os.path.join(d, "page.tex"), "w") as fh:
                fh.write("\\documentclass[10pt]{article}\n" + self.PRE + "\\pagestyle{empty}\n\\begin{document}\n\\noindent "
                         + "\\\\\n".join(page_lines) + "\n\\end{document}\n")
            subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                           capture_output=True, check=True)
            pdf = os.path.join(d, "page.pdf")
            x = subprocess.run(["pdftotext", "-bbox-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout
            bs = [tuple(float(v) for v in m) for m in re.findall(
                r'<line xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)"', x)]
            self.assertEqual(len(bs), len(read_lines))
            wpt, hpt = judge.page_size(pdf, 1)
            k = 200 / 72
            doc = {"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k), "lines": [
                {"type": "text", "text": t, "region": {"top_left_x": int(b[0] * k) - 2, "top_left_y": int(b[1] * k) - 2,
                                                      "width": int((b[2] - b[0]) * k) + 4,
                                                      "height": int((b[3] - b[1]) * k) + 4}}
                for t, b in zip(read_lines, bs)]}]}
            lj = os.path.join(d, "r.lines.json")
            with open(lj, "w") as fh:
                json.dump(doc, fh)
            out = io.StringIO()
            os.makedirs(os.path.join(d, "w"))
            res = judge.judge(pdf, 1, lj, os.path.join(d, "w"), out=out, route="glyph")
        return res, out.getvalue().splitlines()

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_a_bookman_leader_does_not_set_the_helvetica_lines(self):
        bk = ["Chapter Seven: a long Bookman heading over the width", "Another Bookman line with letters in it here"]
        bf = ["A bold Helvetica line that is long and has many letters in it",
              "Another bold Helvetica line which is also long with letters", "A third bold Helvetica line to keep the family on top"]
        body = "Body text in Helvetica 1 with words."
        res, out = self.judge_page([self.BK % t for t in bk] + ["\\textbf{%s}" % t for t in bf] + [body],
                                   bk + ["\\textbf{%s}" % t for t in bf] + [body])
        self.assertIn("family helvetica", out[0])
        self.assertIn("set by setter", out[0])
        self.assertEqual(res["glyph"], 0, [l for l in out if l.startswith(("G ", "F ")) and (l[0] == "F" or l.split()[8] == "1")])
        self.assertGreater(res["glyphs"], 200)

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
    def test_a_bookman_line_is_set_in_bookman_and_a_mixed_line_keeps_its_findings(self):
        res, out = self.judge_page(
            [self.BK % "Chapter Seven: Bookman Heading Here", "Body text in Helvetica number 1 with words and 2345 digits here.",
             "Second line of body text in the Helvetica clone, page 195.",
             self.BK % "Bookman" + " words then Helvetica words in one line 1 2 3."],
            ["Chapter Seven: Bookman Heading Here", "Body text in Helvetica number 1 with words and 2345 digits here.",
             "Second line of body text in the Helvetica clone, page 195.", "Bookman words then Helvetica words in one line 1 2 3."])
        flagged = [l.split() for l in out if l.startswith("G ") and l.split()[8] == "1"]
        self.assertEqual({r[1] for r in flagged}, {"L3"}, "the heading in Bookman, the body in Helvetica: no finding")
        self.assertEqual("".join(r[2] for r in flagged), "Bookman", "a word the reading did not mark is its own finding")


@unittest.skipUnless(shutil.which("pdftoppm"), "needs pdftoppm")
class PageRendersKeepToTheirTag(unittest.TestCase):
    """glyph_scores renders the snippet pages in a thread while it renders the reading's pages into the same work
    folder; with one file prefix each call could list and read the other's half-written page (JudgeNamelessType3: a
    None header match, 2 of 3 runs under load). A tagged call reads only its own files"""

    def test_a_call_ignores_another_tags_half_written_page(self):
        with tempfile.TemporaryDirectory(prefix="test-judge-pgms-") as d:
            with open(os.path.join(d, "b1-1.pgm"), "wb") as fh:
                fh.write(b"P5\n")                                     # another call's page, mid-write
            got = judge.pgms(FIXTURE_T3_DVIPS, [1], 100, d, "r")
            self.assertEqual(set(got), {1})
            w, h, grey, f = got[1]
            self.assertEqual((len(grey), os.path.basename(f)), (w * h, "r1-1.pgm"))
            os.remove(os.path.join(d, "b1-1.pgm"))
            self.assertEqual(os.path.basename(judge.pgms(FIXTURE_T3_DVIPS, [1], 100, d)[1][3]), "b1-1.pgm",
                             "the default tag keeps the name the end-of-page clean-up removes")


class FontToolsOutlastLoad(unittest.TestCase):
    """a font tool's cap ends a hang, never a slow run: fontforge capped at 120 s made a busy machine's page an ERROR
    (eqlists-67, 2026-12-25, dbfcb9d's chain: a Calibri merged from 11 subsets at load 26-29; alone it judged in
    full). Every font tool in ownfont and judge uses the one bound, as long as pdflatex's"""

    def test_one_bound_as_long_as_pdflatex(self):
        from inkdrill import ownfont
        self.assertGreaterEqual(ownfont.FONTFORGE_TIMEOUT, judge.PDFLATEX_TIMEOUT)
        for mod in (ownfont, judge):
            src = open(mod.__file__, encoding="utf-8").read()
            calls = [(m[1], re.search(r"timeout=([^)\s,]+(?: \* len\(jobs\))?)", src[m.end():])[1])
                     for m in re.finditer(r'tool\.run\(\["(fontforge|afm2tfm|tftopl|pltotf)"', src)]
            self.assertTrue(calls, mod.__name__)
            self.assertEqual({t for _, t in calls} - {"FONTFORGE_TIMEOUT", "ownfont.FONTFORGE_TIMEOUT",
                                                       "FONTFORGE_TIMEOUT * len(jobs)"}, set(), mod.__name__)


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class JudgeRefusedLine(unittest.TestCase):
    """a line pdflatex refuses for its own LaTeX is unread: its page ink missing, its characters unpaired rendered
    glyphs (refused_chars, in b_unpaired), so broken LaTeX never pays less than the text compiled (coordinator
    2026-12-25: pdfreader-fb's ital 007 p2, a 27k-character doubled line, 0.018 refused against 0.469 compiled). A
    prose _ or ^, raw as MathPix writes it (21,196 open MathPix lines with an _), is no refusal: it is escaped"""

    PAGE = "The fact bornIn(Al\\_Gore, Washington\\_D.C.) holds for one\\textasciicircum{}two here."

    def test_prose_underscore_and_caret_compile(self):
        with tempfile.TemporaryDirectory(prefix="test-refused-us-") as d:
            res, out = _accent_case(d, "u", self.PAGE, "The fact bornIn(Al_Gore, Washington_D.C.) holds for one^two here.",
                                    route="glyph")
            self.assertEqual(res["not_compiled"], 0, [l for l in out if "NOT_COMPILED" in l])
            self.assertEqual(res["refused_chars"], 0)
            self.assertEqual(res["glyph"] + res["a_unpaired"] + res["b_unpaired"], 0, out[-30:])

    def test_maths_keeps_its_scripts(self):
        self.assertEqual(judge.latex_text("a \\(x_1^2\\) b_c $y^2_k$ d^e"), "a \\(x_1^2\\) b\\_c $y^2_k$ d\\^{}e")
        self.assertEqual(judge.latex_text("\\begin{align} a_1 & b^2 \\end{align}"), "\\begin{align} a_1 & b^2 \\end{align}")

    def test_a_refused_line_pays_its_characters(self):
        with tempfile.TemporaryDirectory(prefix="test-refused-") as d:
            res, out = _accent_case(d, "r", self.PAGE, "The fact bornIn(Al_Gore) \\(\\frac{a}{\\) holds for one two here.",
                                    route="glyph")
            self.assertEqual(res["not_compiled"], 1, out[-20:])
            n = judge.refused_chars("The fact bornIn(Al_Gore) \\(\\frac{a}{\\) holds for one two here.")
            self.assertEqual(res["refused_chars"], n)
            self.assertGreaterEqual(res["b_unpaired"], n)
            self.assertGreater(res["a_unpaired"], 30)          # its page ink stays missing
        self.assertEqual(judge.refused_chars("Smith \\textbf{and} \\(x_1^2\\) 50\\%"), len("Smithandx1250%"))

    def test_a_group_failure_is_not_charged(self):
        # the failures compile_group and _judge give a whole compile all start with one of GROUP_FAILURES
        src = open(judge.__file__, encoding="utf-8").read()
        for said in ("pdflatex timed out", "pdflatex stopped before its end (exit %s)", "no snippet page (document failed)"):
            self.assertIn(said, src)
            self.assertTrue(said.startswith(judge.GROUP_FAILURES), said)
        self.assertFalse("Missing $ inserted.".startswith(judge.GROUP_FAILURES))
        lv = [{"text": "abc"}, {"text": "de f"}, {"text": "ghij"}]
        self.assertEqual(judge.refused_total(lv, {0: "no snippet page (document failed)", 1: "Missing $ inserted.",
                                                  2: "pdflatex timed out"}), 3)


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and shutil.which("kpsewhich"), "needs " + ", ".join(TOOLS))
class JudgeOmlPhiByName(unittest.TestCase):
    """OML's phi1 is TeX's \\varphi (U+03C6) and phi its \\phi (U+03D5); Adobe's list says the opposite, and a page with
    no ToUnicode (dvips + Ghostscript) was read by it: a correct \\varphi was the PHI SYMBOL, unpaired on both sides
    (glyphdrill3-d0 2026-12-25, lib:1ceafcf2936b p11's rtxmi)"""

    def test_a_page_without_tounicode_reads_tex_s_phi(self):
        line = "Let $a\\varphi b + c\\phi d$ hold."
        for name, pre in (("cm", ""), ("tx", "\\usepackage{txfonts}\n")):
            with self.subTest(name), tempfile.TemporaryDirectory(prefix="test-judge-omlphi-", dir=os.environ.get("TMPDIR")) as d:
                _, out = _accent_case(d, name, line, "Let \\( a\\varphi b + c\\phi d \\) hold.", "\\pdfgentounicode=0\n" + pre)
                g = [ln.split() for ln in out if re.match(r"G L0 &#x3(c6|d5);", ln)]
                self.assertEqual(sorted((x[2], x[3], x[4]) for x in g),
                                 [("&#x3c6;", "&#x3c6;", "1"), ("&#x3d5;", "&#x3d5;", "1")], out)
                # the other side: \\phi read for the page's \\varphi is another character, and its ink says so
                res, out = _accent_case(d, name + "-swap", line, "Let \\( a\\phi b + c\\phi d \\) hold.",
                                        "\\pdfgentounicode=0\n" + pre)
                self.assertEqual(res["glyph"], 1, out)

    def test_which_fonts_are_oml_italics(self):
        for f in ("CMMI10", "CMMIB10", "rtxmi", "rtxbmi", "rpxmi", "rpxbmi", "txmi", "EURM10", "EURB7", "LMMathItalic10-Regular"):
            self.assertTrue(judge.OML_ITALIC.match(f), f)
        # Symbol's phi1 IS the PHI SYMBOL (psnfss: \\phi), and CMR's Phi is a capital
        for f in ("StandardSymL", "StandardSymL-Slant", "CMR10", "CMSY10", "rtxr", "MTMI"):
            self.assertFalse(judge.OML_ITALIC.match(f), f)


class PaleInkAndPieces(unittest.TestCase):
    """false findings on right displays (coordinator, 2027-01-01): ink that only a lighter cut shows (scanjudge.pale_ink), and a
    display whose gaps are wider than the reading's, its words placed as rigid pieces (scanjudge.piece_warp)"""

    def test_pale_ink_is_the_component_s_own(self):
        c, q = (0, 0, 20, 30, 1), (100, 200, 120, 230)             # an e: 20 by 30, one hole
        own = (101, 201, 121, 231, 1)
        self.assertEqual(scanjudge.pale_ink(c, q, [own], 1.0, True), [own])
        self.assertEqual(scanjudge.pale_ink(c, q, [(101, 201, 121, 231, 0)], 1.0, True), [])      # a c: no hole
        self.assertEqual(scanjudge.pale_ink(c, q, [(101, 201, 121, 216, 1)], 1.0, False), [])     # half its height
        self.assertEqual(scanjudge.pale_ink(c, q, [(140, 201, 160, 231, 1)], 1.0, False), [])     # beside it

    def test_words_are_placed_as_pieces(self):
        # three words of three letters of different widths; on the page the gap before the second is 90 px wider, before the
        # third 170. One straight map from end to end puts the middle word off its ink
        B, A, x = [], [], 0
        for k, extra in enumerate((0, 90, 170)):
            for w in (12 + 5 * k, 24 - 3 * k, 18 + 4 * k):
                B.append((x, 0, x + w, 30, 0))
                A.append((500 + x + extra, 100, 500 + x + extra + w, 130, 0))
                x += w + 4
            x += 60
        end = B[-1][2]
        flat = lambda c: (500 + c[0] * (1 + 170 / end), 100, 500 + c[2] * (1 + 170 / end), 130)
        self.assertEqual(len(scanjudge.words(B)), 3)
        self.assertLess(scanjudge.on_ink(A, B, flat, 1.0, True), 9)
        part = scanjudge.piece_warp(A, B, flat, 1.0)
        self.assertEqual(scanjudge.on_ink(A, B, part, 1.0, True), 9)
        for a, c in zip(A, B):
            self.assertLessEqual(abs(part(c)[0] + 2 - a[0]), 4)

    def test_a_sign_without_ink_of_its_own(self):
        # the page prints = ; the reading has + on it. And a + that is printed beside the = though the map puts it there
        bars = [(100, 110, 130, 113, 0), (100, 120, 130, 123, 0)]
        eq, plus = [(0, 10, 30, 13, 0), (0, 20, 30, 23, 0)], (50, 0, 80, 30, 0)
        glyphs = [("=", 0, 10, 30, 23, "CMR10"), ("+", 50, 0, 80, 30, "CMR10")]
        mapped = [(eq[0], ("ok", (98, 108, 132, 115), [0])), (eq[1], ("ok", (98, 118, 132, 125), [1])),
                  (plus, ("ok", (98, 100, 132, 133), [0, 1]))]
        self.assertEqual(scanjudge.superfluous(bars, [0, 1], mapped, glyphs, 1.0, []), {id(plus)})
        beside = (135, 101, 165, 131, 0)
        self.assertEqual(scanjudge.superfluous(bars + [beside] + [(0, 0, 20, 30, 0)] * 4, range(7), mapped, glyphs, 1.0, []), set())
        # two printed letters that touch: one component of neither's size
        blob, a, b = [(100, 100, 142, 130, 0)], (0, 0, 20, 30, 0), (22, 0, 42, 30, 0)
        two = [("m", 0, 0, 20, 30, "CMR10"), ("n", 22, 0, 42, 30, "CMR10")]
        on = [(a, ("ok", (98, 98, 122, 132), [0])), (b, ("ok", (120, 98, 144, 132), [0]))]
        self.assertEqual(scanjudge.superfluous(blob, [0], on, two, 1.0, []), set())

    def test_one_word_has_no_pieces(self):
        B = [(0, 0, 12, 30, 0), (16, 0, 30, 30, 0)]
        self.assertIsNone(scanjudge.piece_warp(B, B, lambda c: c[:4], 1.0))


class ScanLineWarp(unittest.TestCase):
    """the scan route's line map (scanjudge.line_warp, coordinator 2026-12-26): a column-profile warp with a cost per
    step off the extent diagonal, a page scale that a line too long cannot squeeze, a blob rule for a degraded scan's
    merged letters, and a small mark placed in y by its word"""

    @staticmethod
    def mask(w, h, rects):
        b = bytearray(w * h)
        for x0, y0, x1, y1 in rects:
            for y in range(y0, y1):
                b[y * w + x0: y * w + x1] = b"\xff" * (x1 - x0)
        return raster.InkMask(bytes(b), w, h)

    def test_a_step_off_the_diagonal_costs(self):
        # a block six columns late: followed where it differs strongly from the paper around it, not where it differs
        # by a shade (a free warp moved any difference onto the page's ink and hid it)
        bg = (0.4, 0.2, 0.8)
        late = lambda col, lo: [col if lo <= x < lo + 5 else bg for x in range(60)]
        faint, strong = (0.5, 0.2, 0.8), (0.9, 0.0, 1.0)
        self.assertEqual(round(scanjudge.warp_columns(late(faint, 26), late(faint, 20), 8, scanjudge.WARP_STEP)[28]), 28)
        self.assertEqual(round(scanjudge.warp_columns(late(strong, 26), late(strong, 20), 8, scanjudge.WARP_STEP)[28]), 22)
        self.assertEqual(round(scanjudge.warp_columns(late(faint, 26), late(faint, 20), 8, 0.0)[28]), 22)  # free: hides it

    def test_a_blob_holds_its_letters_and_a_letter_holds_no_insertion(self):
        A = [(100, 100, 160, 130, 0), (200, 100, 220, 130, 0)]          # a blob of three letters; one letter
        # rendered letters' boxes (a letter's width, 20 px, and the placed box's 2 px each side), no page centre in
        # them: on the blob's ink, three times their width, a merged letter; on a letter's, an inserted one
        on_blob = (118, 98, 142, 112)
        self.assertEqual(scanjudge.warped(A, [0, 1], A[0], on_blob)[0], "ok")
        on_letter = (213, 98, 237, 112)
        self.assertEqual(scanjudge.warped(A, [0, 1], A[1], on_letter)[0], "invented")
        self.assertEqual(scanjudge.warped(A, [0, 1], A[1], (200, 100, 220, 130))[0], "ok")      # its own centre

    def test_the_page_scale(self):
        A = [(0, 0, 100, 10, 0), (0, 20, 200, 30, 0), (0, 40, 300, 50, 0), (0, 60, 10, 90, 0)]
        line = lambda j, w: (j, [j], [(0, 0, w, 40, 0)])
        # three lines: their extents' median (100/50, 200/100, 300/100 -> 2.0)
        self.assertEqual(scanjudge.page_scale(A, [line(0, 50), line(1, 100), line(2, 100)]), 2.0)
        # one line: letter heights (a line's own extents follow the reading): 10 against 40
        self.assertEqual(scanjudge.page_scale(A, [line(0, 50)]), 10 / 40)
        self.assertIsNone(scanjudge.page_scale(A, []))

    def test_a_small_mark_by_its_word(self):
        # page: a word of three letters, then i (stem and dot) and two letters. The reading draws a raised script
        # before word 1 the page lacks: one y map for the line put the i's dot below the page's, invented beside it
        # (ibm50 0205188_page02 L28: 32 dots and commas)
        pw = [(100, 100, 120, 130), (125, 100, 145, 130), (150, 100, 170, 130),
              (220, 108, 226, 130), (220, 96, 226, 102), (231, 100, 251, 130), (256, 100, 276, 130)]
        rw = [(2 * x0, 2 * y0, 2 * x1, 2 * y1) for x0, y0, x1, y1 in pw] + [(150, 120, 180, 150)]
        A, B = [r + (0,) for r in pw], [r + (0,) for r in rw]
        js = list(range(len(A)))
        at = scanjudge.line_warp(A, js, B, self.mask(400, 200, pw), self.mask(800, 400, rw))
        self.assertEqual(scanjudge.warped(A, js, B[4], at(B[4])), ("ok", at(B[4]), [4]))
        # a letter keeps the line's y map: a word's map also lifts a script set at the wrong height onto the page's
        for c in B[:4] + B[5:7]:
            q, p = at(c), scanjudge.placed(A, js, B, c)
            self.assertEqual((q[1], q[3]), (p[1], p[3]), c)
        with mock.patch.object(scanjudge, "SMALL_MARK", 0.0):
            at = scanjudge.line_warp(A, js, B, self.mask(400, 200, pw), self.mask(800, 400, rw))
            self.assertEqual(scanjudge.warped(A, js, B[4], at(B[4]))[0], "invented")

    def test_small_print_is_not_a_line_too_long(self):
        # junkset 2fc6c736d22b-p19 L39: a footnote at 0.62 of the page's scale, its letters as small as its width says;
        # stretched to the page's scale, the right line's second half was invented on paper (0.753 -> 0.958)
        pw = [(100 + 25 * k, 100, 120 + 25 * k, 130) for k in range(6)]
        rw = [(2 * x0, 2 * y0, 2 * x1, 2 * y1) for x0, y0, x1, y1 in pw]
        A, B = [r + (0,) for r in pw], [r + (0,) for r in rw]
        js = list(range(6))
        at = scanjudge.line_warp(A, js, B, self.mask(400, 200, pw), self.mask(800, 400, rw), 0.8)
        self.assertEqual([scanjudge.warped(A, js, c, at(c))[0] for c in B], ["ok"] * 6)
        # twelve letters of the page's own size squeezed onto six: the guard keeps the page's scale, the rest on paper
        rl = [(24 * k, 0, 24 * k + 20, 37) for k in range(12)]
        B2 = [r + (0,) for r in rl]
        kinds = lambda scale: [scanjudge.warped(A, js, c, at(c))[0] for c in B2
                               for at in [scanjudge.line_warp(A, js, B2, self.mask(400, 200, pw),
                                                              self.mask(400, 100, rl), scale)]]
        self.assertEqual(kinds(None).count("invented"), 0)               # squeezed: every letter on ink
        self.assertGreater(kinds(0.8).count("invented"), 0)

    def test_several_letters_under_one_glyph_are_its_holes(self):
        # the LaTeX logo typed for a printed "\\LaTeX{} % logo": a stretched rendered glyph without holes over three
        # page letters, one with a hole, which no other rendered glyph holds (they were "ok": residual 0)
        A = [(100, 100, 115, 130, 0), (120, 100, 135, 130, 1), (140, 100, 155, 130, 0)]
        c, q = (0, 0, 60, 30, 0), (98, 98, 157, 132)
        self.assertEqual(scanjudge.warped(A, [0, 1, 2], c, q, {0, 1, 2})[0], "holes")
        # a % sign's slash holds its circles' centres, and its circles hold them too: not this glyph's holes
        self.assertEqual(scanjudge.warped(A, [0, 1, 2], c, q, {0, 2})[0], "ok")
        # a glyph broken into pieces: no more holes in them than it has
        self.assertEqual(scanjudge.warped(A, [0, 1, 2], c[:4] + (1,), q, {0, 1, 2})[0], "ok")


class ScanRingHoles(unittest.TestCase):
    """ring_holes: a ring the cut at 128 broke keeps its hole; a filled counter and a ring that the lighter cut joins
    to a neighbour do not. The numbers are set6's (synth Times, 175 dpi grey, the judge's 300 dpi render): an o's box
    17 x 17 px, its stroke 3-4 px at grey ~20, its thin diagonal at 140-190 where the ring broke"""
    W, H = 80, 40

    def page(self, gap=160, counter=255, bridge=None, frame=False):
        g = bytearray([252]) * (self.W * self.H)
        def put(x, y, v): g[y * self.W + x] = v
        for y in range(10, 27):                         # an o: a ring of width 3 in a 17 x 17 box at (10, 10)
            for x in range(10, 27):
                r = ((x - 18) ** 2 + (y - 18) ** 2) ** 0.5
                if 5.5 <= r <= 8.5: put(x, y, 20)
                elif r < 5.5: put(x, y, counter)
        for y in range(10, 27):                         # its thin top-right diagonal, lighter than the cut
            for x in range(18, 27):
                r = ((x - 18) ** 2 + (y - 18) ** 2) ** 0.5
                if 5.5 <= r <= 8.5 and x - 18 > 3 and 18 - y > 3: put(x, y, gap)
        if frame:                                       # a box drawn 2 px around the o (no l beside it)
            for t in range(8, 29):
                for a, b in ((t, 8), (t, 28), (8, t), (28, t)): put(a, b, 20)
        else:
            for y in range(10, 27):                     # an l two px right of the o
                for x in range(29, 32): put(x, y, 20)
        if bridge is not None:
            for x in (27, 28): put(x, 18, bridge)
        return g

    def run_side(self, g):
        import tempfile
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as wd:
            pgm = os.path.join(wd, "p-1.pgm")
            with open(pgm, "wb") as fh:
                fh.write(b"P5\n%d %d\n255\n" % (self.W, self.H) + bytes(g))
            real = scanjudge.render
            scanjudge.render = lambda *a, **k: [pgm]
            try:
                A = scanjudge._page_side("x.pdf", 1, wd)[0]
            finally:
                scanjudge.render = real
        return sorted(A)

    def o_holes(self, g):
        return next(c[4] for c in self.run_side(g) if c[0] == 10)

    def test_a_broken_ring_keeps_its_hole(self):
        g = self.page()
        m = raster.binarize(bytes(g), self.W, self.H)
        self.assertEqual([h for *_, h in scanjudge.ink_components(m) if _[0] == 10], [0])   # broken at 128
        self.assertEqual(self.o_holes(g), 1)

    def test_an_unbroken_ring_and_a_filled_counter_are_unchanged(self):
        self.assertEqual(self.o_holes(self.page(gap=20)), 1)
        self.assertEqual(self.o_holes(self.page(counter=60)), 0)        # the scan filled it: still a HOLES finding

    def test_a_hole_the_lighter_cut_closes_does_not_fall(self):
        """a counter at grey 150: open at 128, ink at RING_CUT. The count at 128 stands (holes never fall)"""
        self.assertEqual(self.o_holes(self.page(gap=20, counter=150)), 1)

    def test_the_rings_own_component_not_a_frame_around_it(self):
        """two components of the lighter cut hold the o's box, its own and the frame's: the smaller is the o"""
        side = self.run_side(self.page(frame=True))
        self.assertEqual([c[4] for c in side if c[0] == 10], [1])

    def test_a_gap_lighter_than_the_ring_cut_stays_open(self):
        self.assertGreaterEqual(200, scanjudge.RING_CUT)
        self.assertEqual(self.o_holes(self.page(gap=200)), 0)

    def test_a_ring_joined_to_its_neighbour_keeps_its_count(self):
        """the bridge to the l closes at the lighter cut too: the component reaches past its margin, holes stand"""
        self.assertEqual(self.o_holes(self.page(bridge=160)), 0)
        self.assertEqual(self.o_holes(self.page(bridge=250)), 1)

    def test_holes_never_fall_and_the_boxes_stay(self):
        g = self.page()
        side = self.run_side(g)
        m = raster.binarize(bytes(g), self.W, self.H)
        base = sorted((x0, y0, x1 + 1, y1 + 1, h) for x0, y0, x1, y1, a, h in scanjudge.ink_components(m) if a >= 4)
        self.assertEqual([c[:4] for c in side], [c[:4] for c in base])
        self.assertTrue(all(s[4] >= b[4] for s, b in zip(side, base)))
        self.assertTrue(any(s[4] > b[4] for s, b in zip(side, base)))
