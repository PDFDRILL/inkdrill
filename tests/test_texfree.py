"""texfree: judge_batch's setter without TeX. What it covers (both sides of every refusal), compile_group's contract
(fonts' page first, job j's line i on page first + i + 1), and its pages against pdfTeX's for the 15 fixture lines
(tests/fixtures/texpage-shipped.pdf, recorded through the judge's own document)."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest

from inkdrill import texfree as F
from tests.test_pdfwrite import FIX, HAVE_TREE
from tests.test_texpage import blocks

LINES = [b.partition("\n")[0] for b in blocks()]


@unittest.skipUnless(HAVE_TREE, "needs the TeX tree (kpsewhich, TFMs, Type 1 fonts)")
class G1_Covers(unittest.TestCase):
    def test_what_texpage_sets_is_covered_and_nothing_else(self):
        self.assertTrue(F.covers(LINES, [10.0] * len(LINES), ""))
        self.assertFalse(F.covers(LINES, [10.0] * len(LINES), "\\usepackage{mathpazo}"))   # a preamble
        self.assertFalse(F.covers(LINES[:2], [10.0, 12.0], ""))                              # another size
        self.assertFalse(F.covers([], [], ""))                                               # nothing to set
        self.assertFalse(F.covers(LINES[:1] + ["\\(\\sqrt{x}\\)"], [10.0, 10.0], ""))        # one line refused
        self.assertTrue(F.covers(["\\(x^{2}\\)"], [10.0], ""))


@unittest.skipUnless(HAVE_TREE, "needs the TeX tree (kpsewhich, TFMs, Type 1 fonts)")
class G2_CompileGroupContract(unittest.TestCase):
    def test_first_pages_and_the_page_count(self):
        jobs = [(LINES[:6], [10.0] * 6), (LINES[6:], [10.0] * (len(LINES) - 6))]
        with tempfile.TemporaryDirectory() as tmp:
            pdf, got = F.compile_group(jobs, "", tmp)
            with open(pdf, "rb") as fh: data = fh.read()
            self.assertEqual(data.count(b"/Type /Page\n") + data.count(b"/Type /Page "), 1 + len(LINES))
        self.assertEqual([g[2] for g in got], [1, 7])
        self.assertEqual([(len(g[0]), g[1]) for g in got], [(0, set()), (0, set())])

    def test_a_preamble_is_refused(self):
        with self.assertRaises(ValueError), tempfile.TemporaryDirectory() as tmp:
            F.compile_group([(LINES[:1], [10.0])], "\\usepackage{x}", tmp)


@unittest.skipUnless(HAVE_TREE and shutil.which("pdftoppm"), "needs the TeX tree and pdftoppm")
class G2_PagesEqualPdfTeX(unittest.TestCase):
    def test_every_line_page_renders_as_the_judges_document_does(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdf, got = F.compile_group([(LINES, [10.0] * len(LINES))], "", tmp)
            bad = []
            for p in range(2, len(LINES) + 2):
                a, b = (subprocess.run(["pdftoppm", "-gray", "-r", "300", "-f", str(p), "-l", str(p), f],
                                       capture_output=True, check=True).stdout
                        for f in (pdf, os.path.join(FIX, "texpage-shipped.pdf")))
                if a != b: bad.append(p)
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
