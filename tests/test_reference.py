"""inkdrill/reference.py: a compiled reference judged against a scan beside MathPix (`inkcmp-reference`)"""
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from inkdrill import judge, reference as R

TOOLS = ("pdflatex", "mutool", "pdftoppm", "pdfinfo", "pdftotext")


def ch(c, x0, y0, x1, y1, row, lb=None):
    """one printed character as `printed` gives it"""
    return (c, x0, y0, x1, y1, row, lb or (x0, y0, x1, y1))


class Cer(unittest.TestCase):
    def test_counts_edits_over_the_other_length(self):
        self.assertEqual(R.cer("abc", "abc"), 0.0)
        self.assertAlmostEqual(R.cer("abd", "abc"), 1 / 3)
        self.assertAlmostEqual(R.cer("ab", "abcd"), 2 / 4)
        self.assertEqual(R.cer("", ""), 0.0)
        self.assertEqual(R.cer("x", ""), 1.0)


class Assign(unittest.TestCase):
    def test_in_order_each_glyph_takes_its_partners_line(self):
        rc = [ch(c, 0, 0, 1, 1, 0) for c in "abcdef"]
        sc = [(c, 0) for c in "abc"] + [(c, 1) for c in "def"]
        self.assertEqual(R.assign(rc, sc), [0, 0, 0, 1, 1, 1])

    def test_an_unaligned_glyph_goes_with_the_one_before(self):
        rc = [ch(c, 0, 0, 1, 1, 0) for c in "abXcd"]
        sc = [(c, 0) for c in "ab"] + [(c, 1) for c in "cd"]
        self.assertEqual(R.assign(rc, sc), [0, 0, 0, 1, 1])

    def test_a_number_beside_a_display_row_finds_its_own_line(self):
        # the reference prints row 1, the number, row 2; the other reading the display (line 0), then the number
        # (line 1): one alignment keeps both orders and gave the number to the display (lib:0002b8363d48 p2, L23)
        rc = [ch(c, 0, 0, 1, 1, 0) for c in "aaaa(0.1)bbbb"]
        sc = [(c, 0) for c in "aaaabbbb"] + [(c, 1) for c in "(0.1)"]
        self.assertEqual(R.assign(rc, sc), [0] * 4 + [1] * 5 + [0] * 4)

    def test_the_out_of_order_pass_takes_no_lone_letter(self):
        rc = [ch(c, 0, 0, 1, 1, 0) for c in "aaaaZbbbb"]
        sc = [(c, 0) for c in "aaaabbbb"] + [(c, 1) for c in "Z"]
        self.assertEqual(R.assign(rc, sc)[4], 0)                     # below MIN_BLOCK: with the glyph before
        rc = [ch(c, 0, 0, 1, 1, 0) for c in "aaaaZZZbbbb"]
        sc = [(c, 0) for c in "aaaabbbb"] + [(c, 1) for c in "ZZZ"]
        self.assertEqual(R.assign(rc, sc)[4:7], [1, 1, 1])           # at MIN_BLOCK: its own line


class Stacked(unittest.TestCase):
    def run_(self, x0, x1, y0, y1):
        return {"x0": x0, "x1": x1, "y0": y0, "y1": y1}

    def test_rows_of_a_display_stack(self):
        self.assertTrue(R.stacked([self.run_(218, 291, 413, 428), self.run_(219, 290, 428, 441)]))

    def test_a_wrapped_sentence_does_not(self):
        # the tail of one reference row, then the head of the next, left of where the tail began
        self.assertFalse(R.stacked([self.run_(300, 500, 100, 110), self.run_(70, 200, 112, 122)]))

    def test_side_by_side_does_not(self):
        self.assertFalse(R.stacked([self.run_(70, 200, 100, 110), self.run_(210, 300, 100, 110)]))


class Compose(unittest.TestCase):
    def test_runs_of_one_row_keep_their_distance(self):
        # mutool cuts a row at a wide gap into two stext lines: the second run kept 11 pt off, not RUN_GAP
        lb1, lb2 = (206, 322, 286, 336), (297, 322, 377, 336)
        rc = [ch("a", 206, 322, 286, 336, 0, lb1), ch("b", 297, 322, 377, 336, 1, lb2)]
        p = R.compose(rc, [0, 0], 1, 800.0)[0]
        a, b = p["runs"]
        self.assertAlmostEqual((b["at"][0] - a["at"][0]) - (a["box"][2] - a["box"][0]), 297 - 286 - 1.0)

    def test_runs_of_two_rows_are_a_word_apart(self):
        rc = [ch("a", 300, 100, 500, 110, 0), ch("b", 70, 112, 200, 122, 1)]
        p = R.compose(rc, [0, 0], 1, 800.0)[0]
        a, b = p["runs"]
        self.assertAlmostEqual((b["at"][0] - a["at"][0]) - (a["box"][2] - a["box"][0]), R.RUN_GAP)

    def stack(self, tall):
        rc = [ch("a", 218, 413, 291, 428, 0), ch("b", 219, 428, 290, 441, 1)]
        return R.compose(rc, [0, 0], 1, 800.0, tall)[0]

    def test_a_tall_line_whose_runs_stack_keeps_its_rows(self):
        a, b = self.stack({0})["runs"]
        self.assertLess(abs(a["at"][0] - b["at"][0]), 2)             # one above the other
        self.assertGreater(a["at"][1], b["at"][1])                   # row 1 above row 2 (y up)

    def test_a_line_not_tall_is_set_side_by_side(self):
        a, b = self.stack(set())["runs"]
        self.assertGreater(b["at"][0], a["at"][0] + 70)
        self.assertEqual(a["at"][1] + (a["box"][3] - a["box"][1]), b["at"][1] + (b["box"][3] - b["box"][1]))


class Verdict(unittest.TestCase):
    """every verdict class fires, through page() with the tools stood in for"""

    def verdict(self, ref_text, mp_text, ref_res, mp_res, mathpix="m.json"):
        rc = [ch(c, 10 * k, 0, 10 * k + 8, 10, 0) for k, c in enumerate(ref_text)]
        lv = [{"text": mp_text, "region": {"top_left_x": 0, "top_left_y": 0, "width": 9, "height": 9}}]

        def fake_judge(scan, pno, lj, wd, out, route, snippet=None):
            r = ref_res if snippet else mp_res
            out.write("SCAN1 comps 9 residual %s\n" % r if r is not None else "SCAN1 comps 0 residual NOT_RUN\n")

        with tempfile.TemporaryDirectory(prefix="test-ref-verdict-") as d, \
                mock.patch.object(R, "printed", lambda pdf, page: (rc, 800.0)), \
                mock.patch.object(R, "reading_stream", lambda lj, pno, wd: ([(c, 0) for c in mp_text], lv)), \
                mock.patch.object(R.J, "judge", fake_judge), \
                mock.patch.object(R.subprocess, "run"):
            return R.page("s.pdf", 1, "r.pdf", 1, mathpix, None, d)["verdict"]

    def test_lower_counts(self):
        self.assertEqual(self.verdict("abcdef", "abcdef", 0.10, 0.15), "counts")

    def test_a_tie_counts(self):
        self.assertEqual(self.verdict("abcdef", "abcdef", 0.1007, 0.0990), "counts")
        # the measured 95th percentile of MathPix's own text, reflowed, against MathPix (20 outside scan pages)
        self.assertEqual(self.verdict("abcdef", "abcdef", 0.2000 + 0.0483, 0.2000), "counts")

    def test_above_by_more_than_a_tie(self):
        self.assertEqual(self.verdict("abcdef", "abcdef", 0.0990 + R.TIE + 0.001, 0.0990), "unchecked above-mathpix")

    def test_another_page_is_flagged_whatever_its_ink(self):
        self.assertEqual(self.verdict("abcdef", "uvwxyz", 0.0, 0.5), "unchecked page-content-differs")

    def test_no_residual(self):
        self.assertEqual(self.verdict("abcdef", "abcdef", None, 0.1), "unchecked no-residual")

    def test_no_second_reading(self):
        self.assertEqual(self.verdict("abcdef", "abcdef", 0.1, 0.1, mathpix=None), "unchecked no-second-reading")


class PageCount(unittest.TestCase):
    """G1: pages paired by order, a count mismatch refused before anything is judged"""

    def run_main(self, n, m):
        out = io.StringIO()
        with mock.patch.object(R, "page_count", lambda pdf: n if pdf == "s.pdf" else m), \
                mock.patch.object(R, "page", return_value={"verdict": "counts"}) as pg, redirect_stdout(out):
            code = R.main(["s.pdf", "r.pdf", "--mathpix", "m.json", "--work", "w"])
        return code, out.getvalue(), pg.call_count

    def test_a_mismatch_is_refused(self):
        code, text, calls = self.run_main(3, 2)
        self.assertEqual((code, calls), (2, 0))
        self.assertIn("REFUSED pages: scan 3, reference 2", text)

    def test_equal_counts_are_paired_in_order(self):
        code, text, calls = self.run_main(2, 2)
        self.assertEqual((code, calls), (0, 2))
        self.assertIn("REFERENCE pages 2 counts 2 unchecked 0", text)


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs " + ", ".join(TOOLS))
class PositiveControl(unittest.TestCase):
    """a born page against itself: the reference's own ink, cut along the reading's lines, judged by the scan route.
    A display of two rows with its number beside the first row is the case both new rules exist for"""
    BODY = ("\\noindent Wenn also die Koefficienten gegeben sind, so findet man leicht\n"
            "\\begin{equation}\\begin{aligned} a+b&=c\\\\ d&=e+f\\end{aligned}\\end{equation}\n"
            "\\noindent die Wurzeln der Gleichung.\n")
    LINES = ["Wenn also die Koefficienten gegeben sind, so findet man leicht",
             "\\[\\begin{aligned} a+b&=c\\\\ d&=e+f\\end{aligned}\\]", "(1)", "die Wurzeln der Gleichung."]
    TYPES = ["text", "math", "equation_number", "text"]

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-ref-control-")
        d = cls.tmp.name
        with open(os.path.join(d, "page.tex"), "w") as fh:
            fh.write("\\documentclass[10pt]{article}\\usepackage[margin=2.5cm]{geometry}\\usepackage{amsmath}\n"
                     "\\pagestyle{empty}\\begin{document}\n" + cls.BODY + "\\end{document}\n")
        subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d,
                       capture_output=True, check=True)
        cls.pdf = os.path.join(d, "page.pdf")
        x = subprocess.run(["pdftotext", "-bbox", cls.pdf, "-"], capture_output=True, text=True, check=True).stdout
        words = [(float(m[1]), float(m[2]), float(m[3]), float(m[4]), m[5]) for m in
                 re.finditer(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>', x)]
        top, bottom = min(w[1] for w in words), max(w[1] for w in words)
        groups = [[w for w in words if w[1] == top], [], [w for w in words if w[4] == "(1)"],
                  [w for w in words if w[1] == bottom]]
        groups[1] = [w for w in words if not any(w in g for g in (groups[0], groups[2], groups[3]))]
        wpt, hpt = judge.page_size(cls.pdf, 1)
        k = 200 / 72
        lines = []
        for t, typ, g in zip(cls.LINES, cls.TYPES, groups):
            b = (min(w[0] for w in g), min(w[1] for w in g), max(w[2] for w in g), max(w[3] for w in g))
            lines.append({"type": typ, "text": t, "region": {
                "top_left_x": int(b[0] * k) - 2, "top_left_y": int(b[1] * k) - 2,
                "width": int((b[2] - b[0]) * k) + 4, "height": int((b[3] - b[1]) * k) + 4}})
        cls.lj = os.path.join(d, "r.lines.json")
        with open(cls.lj, "w") as fh:
            json.dump({"pages": [{"page": 1, "page_width": round(wpt * k), "page_height": round(hpt * k),
                                  "lines": lines}]}, fh)
        cls.rec = R.page(cls.pdf, 1, cls.pdf, 1, cls.lj, None, os.path.join(d, "w"))
        with open(os.path.join(d, "w", "reference.judge.out")) as fh:
            cls.out = fh.read()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_page_against_itself_counts(self):
        self.assertEqual(self.rec["verdict"], "counts", self.rec)
        self.assertLessEqual(self.rec["residual"], self.rec["residual_mathpix"] + R.TIE)
        self.assertLess(self.rec["cer_mathpix"], 0.05)

    def test_its_display_and_number_have_no_invented_ink(self):
        # rows set side by side, or the number given to the display, were invented ink on the born page
        bad = [ln for ln in self.out.splitlines() if re.match(r"S L[12] (invented|invented-word|swap)\b", ln)]
        self.assertEqual(bad, [], self.out[-800:])

    def test_its_snippet_is_the_reference_not_a_compile(self):
        self.assertTrue(os.path.exists(os.path.join(self.tmp.name, "w", "reference-lines.pdf")))
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "w", "reference", "lines.tex")))


if __name__ == "__main__":
    unittest.main()
