"""tools/facescore.py: c7's normalisation and edit, the display collection by widened box, missed and false
displays, the scan PDF wrapper, the reader run (lines.json, stdout JSON, nothing), the summary's classes.
Hermetic: the reader is a stub script; no faceset pages are read."""
import ast
import json
import os
import re
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import facescore as S                    # noqa: E402

DPI = 175.0


def truth(boxes_latex):
    return {"page": {"dpi": DPI, "width_px": 1447, "height_px": 2047},
            "formulas": [{"kind": "display", "latex": t, "box_px": b} for b, t in boxes_latex]}


def page(lines, region_dpi=400.0):
    """a reading page whose regions are at region_dpi (units_frame); lines: (type, truth-px box, text)"""
    k = region_dpi / DPI
    out = []
    for typ, (x0, y0, x1, y1), text in lines:
        out.append({"type": typ, "text": text, "region": {"top_left_x": x0 * k, "top_left_y": y0 * k,
                                                          "width": (x1 - x0) * k, "height": (y1 - y0) * k}})
    return {"page": 1, "units_frame": {"px": {"dpi": region_dpi}}, "lines": out}


class Measure(unittest.TestCase):
    def test_norm_drops_what_c7_drops_and_keeps_the_rest(self):
        self.assertEqual(S.norm("\\[ a &= b \\\\ c \\tag{3} \\]"), "a=bc")
        self.assertEqual(S.norm("\\begin{aligned}x\\end{aligned}"), "x")
        self.assertEqual(S.norm("\\frac{a}{b}"), "\\frac{a}{b}")
        self.assertEqual(S.norm(None), "")

    def test_edit_counts_each_operation_once(self):
        self.assertEqual(S.edit("abc", "abc"), 0)
        self.assertEqual(S.edit("abc", "axc"), 1)
        self.assertEqual(S.edit("abc", "ac"), 1)
        self.assertEqual(S.edit("ac", "abc"), 1)
        self.assertEqual(S.edit("", "abc"), 3)
        self.assertEqual(S.edit("kitten", "sitting"), 3)


class ScorePage(unittest.TestCase):
    T = truth([((100, 100, 300, 150), "a+b"), ((100, 400, 300, 500), "\\frac{x}{y}"), ((100, 700, 300, 750), "zz")])

    def test_exact_missed_false_and_top_first_join(self):
        P = page([("math", (110, 105, 290, 145), "\\[a+b\\]"),                       # display 0: exact
                  ("math", (110, 455, 290, 495), "{y}"),                            # display 1, lower half
                  ("math", (110, 405, 290, 450), "\\frac{x}"),                      # display 1, upper half
                  ("text", (110, 705, 290, 745), "zz"),                             # a text line: not maths
                  ("math", (110, 1200, 290, 1250), "q")])                           # in no display: false
        rows, false = S.score_page(self.T, P)
        self.assertEqual([r[:2] for r in rows], [(0, 0), (1, 0), (2, 2)])
        self.assertEqual(rows[2], (2, 2, 2, 0))                                     # missed: full length, nothing read
        self.assertEqual(false, 1)

    def test_a_reversed_join_is_not_exact(self):
        """the oracle for top-first: the same two lines joined bottom first cost edits"""
        self.assertGreater(S.edit(S.norm("\\frac{x}{y}"), "{y}\\frac{x}"), 0)

    def test_the_slack_is_the_shared_constant_on_both_sides(self):
        s = S.SLACK_PT * DPI / 72.0
        self.assertAlmostEqual(s, 5.0)                                               # c7's 5 px at 175 dpi
        cy = 125.0
        for dx, inside in ((s - 0.5, True), (s + 0.5, False)):
            cx = 300 + dx
            P = page([("math", (cx - 1, cy - 1, cx + 1, cy + 1), "a+b")])
            rows, false = S.score_page(self.T, P)
            self.assertEqual((rows[0][1] == 0, false == 0), (inside, inside), dx)

    def test_no_page_scores_every_display_missed(self):
        rows, false = S.score_page(self.T, None)
        self.assertEqual([r[1] for r in rows], [3, len("\\frac{x}{y}"), 2])
        self.assertEqual(false, 0)

    def test_region_dpi_scales_regions_into_truth_px(self):
        for rdpi in (400.0, 250.0):
            rows, false = S.score_page(self.T, page([("math", (110, 105, 290, 145), "a+b")], rdpi))
            self.assertEqual((rows[0][1], false), (0, 0))

    def test_page_one_is_taken_from_two(self):
        r = {"pages": [{"page": 2, "lines": []}, {"page": 1, "lines": ["x"]}]}
        self.assertEqual(S.page_one(r)["page"], 1)
        self.assertEqual(S.page_one({"pages": [{"lines": []}]}), {"lines": []})
        self.assertIsNone(S.page_one(None))


class ScanPdf(unittest.TestCase):
    def test_the_wrapper_holds_the_pixels_at_the_given_dpi(self):
        w, h = 7, 5
        gray = bytes((i * 37) % 256 for i in range(w * h))
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.pgm")
            with open(p, "wb") as f:
                f.write(b"P5\n# c\n%d %d\n255\n" % (w, h) + gray)
            pdf = S.pdf_of_pgm(p, DPI)
        mb = [float(v) for v in re.search(rb"/MediaBox \[([^\]]*)\]", pdf).group(1).split()]
        self.assertAlmostEqual(mb[2], w * 72 / DPI, places=3)
        self.assertAlmostEqual(mb[3], h * 72 / DPI, places=3)
        m = re.search(rb"/Length (\d+) >>\nstream\n", pdf[pdf.index(b"/Subtype /Image"):])
        start = pdf.index(b"/Subtype /Image") + m.end()
        self.assertEqual(zlib.decompress(pdf[start:start + int(m.group(1))]), gray)
        xref = int(re.search(rb"startxref\n(\d+)", pdf).group(1))
        offs = [int(x) for x in re.findall(rb"(\d{10}) 00000 n", pdf[xref:])]
        self.assertEqual([pdf[o:o + 8] for o in offs], [b"%d 0 obj\n" % k for k in range(1, 6)])


STUB = """import json, shutil, sys
mode, src, pdf = sys.argv[1], sys.argv[2], sys.argv[3]
if mode == "file": shutil.copy(src, pdf[:-4] + ".lines.json")
elif mode == "stdout": print("log line"); print(json.dumps(json.load(open(src))))
sys.exit(3 if mode == "none" else 0)
"""


class Reader(unittest.TestCase):
    def test_lines_json_then_stdout_then_nothing(self):
        reading = {"pages": [{"page": 1, "lines": []}]}
        with tempfile.TemporaryDirectory() as d:
            stub, src = os.path.join(d, "stub.py"), os.path.join(d, "r.json")
            with open(stub, "w") as f:
                f.write(STUB)
            with open(src, "w") as f:
                json.dump(reading, f)
            for mode, want, code in (("file", reading, 0), ("stdout", reading, 0), ("none", None, 3)):
                w = os.path.join(d, mode)
                os.makedirs(w)
                open(os.path.join(w, "page.pdf"), "wb").close()
                got, c, _ = S.run_reader([sys.executable, stub, mode, src], "page.pdf", w, 60)
                self.assertEqual((got, c), (want, code), mode)


class Summary(unittest.TestCase):
    def test_every_column_class_fires_and_all_adds_the_faces(self):
        rows = [("scan", "a", "p1", 0, 0, 5, 5), ("scan", "a", "p1", 1, 4, 4, 0), ("scan", "b", "p1", 0, 2, 6, 7),
                ("scan", "b", "p1", 1, 2, 2, 2),       # all wrong but read: not missed
                ("born", "a", "p1", 0, 0, 5, 5)]
        pages = [("scan", "a", "p1", 0, 1, 2.0), ("scan", "b", "p1", 1, 0, 4.0), ("born", "a", "p1", 0, 0, 1.0)]
        H = S.SUM_HEAD
        got = {(r[0], r[1]): dict(zip(H, r)) for r in S.summarise(rows, pages)}
        self.assertEqual(got[("scan", "a")]["exact"], 1)
        self.assertEqual(got[("scan", "a")]["missed"], 1)
        self.assertEqual(got[("scan", "a")]["false"], 1)
        self.assertEqual(got[("scan", "b")]["failed"], 1)
        self.assertEqual(got[("scan", "b")]["missed"], 0)
        al = got[("scan", "ALL")]
        self.assertEqual((al["pages"], al["displays"], al["edits"], al["truth_chars"], al["seconds_per_page"]),
                         (2, 4, 8, 17, "3.00"))
        self.assertEqual(got[("born", "ALL")]["edits"], 0)
        self.assertEqual([k[0] for k in got], ["scan", "scan", "scan", "born", "born"])


class Syntax(unittest.TestCase):
    def test_python_37(self):
        path = os.path.join(os.path.dirname(__file__), "..", "tools", "facescore.py")
        with open(path, encoding="utf-8") as fh:
            ast.parse(fh.read(), feature_version=(3, 7))


if __name__ == "__main__":
    unittest.main()
