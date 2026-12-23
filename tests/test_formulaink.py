"""formulaink (T-0179): a formula's readings against its image by ink, and build/inkcmp-formula held equal to it.

The fixtures are real renderings, not drawn masks: pdflatex sets each formula once, ghostscript renders that page at
300 dpi as the "image" (the PatentME TIFFs' resolution) and the readings at 600 dpi, as bin/inkcmp-formula does."""
import csv
import math
import os
import shutil
import subprocess
import tempfile
import unittest

from inkdrill import formulaink as F

TOOLS = ("pdflatex", "gs")
BIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin", "inkcmp-formula")
HAVE = all(shutil.which(t) for t in TOOLS)


def _pdf(d, name, formulas):
    """one page per formula (None: an empty box, as pdfdrill sets a reading that did not compile)"""
    body = "".join("\\begin{patrow}%s\\end{patrow}\n" % ("$\\displaystyle %s$" % f if f else "\\phantom{x}")
                   for f in formulas)
    with open(os.path.join(d, name + ".tex"), "w") as fh:
        fh.write("\\documentclass[12pt,border=1pt,multi=patrow]{standalone}\n\\usepackage{amsmath}\n"
                 "\\begin{document}\n" + body + "\\end{document}\n")
    subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", name + ".tex"], cwd=d,
                   capture_output=True, check=True)
    return os.path.join(d, name + ".pdf")


def _pages(path):
    data, at, out = open(path, "rb").read(), 0, []
    while True:
        p, at = F.read_pgm(data, at)
        if p is None:
            return out
        out.append(p)


@unittest.skipUnless(HAVE and os.path.exists(F.INKCMP_FORMULA), "needs pdflatex, gs and build/inkcmp-formula")
class FormulaInk(unittest.TestCase):
    IMAGE = ["S_c = \\frac{|\\bar A|}{|L|}", "y = ax + b", "\\int_{x_i}^{x_{i+1}} f(x)\\,dx = 1"]
    RIGHT = IMAGE
    WRONG = ["y = ax + b", "\\int_{x_i}^{x_{i+1}} f(x)\\,dx = 1", "S_c = \\frac{|\\bar A|}{|L|}"]

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-formulaink-")
        d = cls.tmp.name
        cls.img, cls.right, cls.wrong, cls.empty = (os.path.join(d, n + ".pgm") for n in ("img", "right", "wrong", "empty"))
        F.render(_pdf(d, "image", cls.IMAGE), 300, cls.img)
        F.render(_pdf(d, "right", cls.RIGHT), 600, cls.right)
        F.render(_pdf(d, "wrong", cls.WRONG), 600, cls.wrong)
        F.render(_pdf(d, "empty", [cls.RIGHT[0], None, cls.RIGHT[2]]), 600, cls.empty)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def c_out(self, *readings):
        p = subprocess.run([F.INKCMP_FORMULA, self.img] + list(readings), capture_output=True, text=True, check=True)
        return [ln.split() for ln in p.stdout.splitlines()]

    def test_c_equals_the_python_rule(self):
        """the C program is the module's rule, string for string, on every page of three readings at once"""
        rows = self.c_out(self.right, self.wrong, self.empty)
        imgs = _pages(self.img)
        py = [[F.fmt(F.residual(i, r)) for i, r in zip(imgs, _pages(p))] for p in (self.right, self.wrong, self.empty)]
        self.assertEqual([r[0] for r in rows], ["1", "2", "3"])
        self.assertEqual([r[1:] for r in rows], [list(x) for x in zip(*py)])

    def test_right_reading_beats_a_wrong_one(self):
        rows = self.c_out(self.right, self.wrong)
        for page, right, wrong in rows:
            self.assertLess(float(right), 0.05, "the same formula at the image's height: page %s" % page)
            self.assertGreater(float(wrong), 3 * float(right) + 0.1, "another formula: page %s" % page)

    def test_a_reading_at_another_type_size_pays_the_scale_term(self):
        """G5: the same formula rendered at 1200 dpi, twice the type size: its ink, scaled to the image's height, is
        what it was at 600 dpi, but it pays SCALE_WEIGHT * ln 2 more (the planted one-line formula of gate 3)"""
        big = os.path.join(self.tmp.name, "big.pgm")
        F.render(os.path.join(self.tmp.name, "right.pdf"), 1200, big)
        imgs, at600, at1200 = _pages(self.img), _pages(self.right), _pages(big)
        for i, a, b in zip(imgs, at600, at1200):
            d = F.residual(i, b) - F.residual(i, a)
            self.assertGreater(d, 0.6 * F.SCALE_WEIGHT * math.log(2))
            self.assertLess(d, 1.4 * F.SCALE_WEIGHT * math.log(2))
        rows = self.c_out(big)
        self.assertEqual([r[1] for r in rows], [F.fmt(F.residual(i, b)) for i, b in zip(imgs, at1200)])

    def test_an_empty_box_has_no_residual(self):
        self.assertEqual([r[1] for r in self.c_out(self.empty)][1], "NA")
        self.assertNotEqual([r[1] for r in self.c_out(self.empty)][0], "NA")

    def test_page_counts_must_agree(self):
        d = self.tmp.name
        F.render(_pdf(d, "short", self.RIGHT[:2]), 600, os.path.join(d, "short.pgm"))
        p = subprocess.run([F.INKCMP_FORMULA, self.img, os.path.join(d, "short.pgm")], capture_output=True, text=True)
        self.assertEqual(p.returncode, 3)
        self.assertIn("differ in pages", p.stderr)

    def test_batch_rows_carry_status_and_compare_only_inked_pages(self):
        """a batch folder as contracts/patentme-ink.md has it: a not_compiled p2t row keeps its reason and gets NA even
        though its page is compared by the C program; an ok row gets the C program's residual"""
        b = os.path.join(self.tmp.name, "batch-0001")
        os.makedirs(b, exist_ok=True)
        shutil.copy(_pdf(self.tmp.name, "images-clean", self.IMAGE), os.path.join(b, "images-clean.pdf"))
        shutil.copy(os.path.join(self.tmp.name, "right.pdf"), os.path.join(b, "mathml.pdf"))
        shutil.copy(os.path.join(self.tmp.name, "empty.pdf"), os.path.join(b, "p2t.pdf"))
        with open(os.path.join(b, "rows.tsv"), "w", newline="") as fh:
            w = csv.writer(fh, delimiter="\t", lineterminator="\n")
            w.writerow(["page", "img_name", "image_link", "display_type", "mathml_status", "mathml_reason",
                        "p2t_status", "p2t_reason", "face"])
            for n in (1, 2, 3):
                w.writerow([n, "EPX_imgb%04d.tif" % n, "-", "block", "ok", "",
                            "not_compiled" if n == 2 else "ok", "Missing } inserted." if n == 2 else "", "times"])
        work = os.path.join(self.tmp.name, "work")
        os.makedirs(work, exist_ok=True)
        rows = F.batch_rows(b, work)
        self.assertEqual(len(rows), 6)
        p2t = [r for r in rows if r["source"] == "p2t"]
        self.assertEqual((p2t[1]["status"], p2t[1]["reason"], p2t[1]["residual"]),
                         ("not_compiled", "Missing } inserted.", "NA"))
        self.assertTrue(all(r["residual"] != "NA" for r in rows if r["status"] == "ok"))
        self.assertLess(float(rows[0]["residual"]), 0.05)

    def _batch(self, name, p2t_pdf):
        b = os.path.join(self.tmp.name, name)
        os.makedirs(b, exist_ok=True)
        shutil.copy(_pdf(self.tmp.name, "images-clean", self.IMAGE), os.path.join(b, "images-clean.pdf"))
        shutil.copy(os.path.join(self.tmp.name, "right.pdf"), os.path.join(b, "mathml.pdf"))
        shutil.copy(p2t_pdf, os.path.join(b, "p2t.pdf"))
        with open(os.path.join(b, "rows.tsv"), "w", newline="") as fh:
            w = csv.writer(fh, delimiter="\t", lineterminator="\n")
            w.writerow(["page", "img_name", "mathml_status", "mathml_reason", "p2t_status", "p2t_reason", "face"])
            for n in (1, 2, 3):
                w.writerow([n, "EPX_imgb%04d.tif" % n, "ok", "", "ok", "", "times"])
        return b

    def test_sources_column_names_the_readings(self):
        """T-0181: a rows.tsv `sources` column (author,mathpix,ours,blob2tex) names the readings, in its order; each is
        <src>.pdf with its own status; a row not compiled keeps NA. Without the column it is mathml and p2t (above)"""
        b = os.path.join(self.tmp.name, "batch-born")
        os.makedirs(b, exist_ok=True)
        shutil.copy(_pdf(self.tmp.name, "images-clean", self.IMAGE), os.path.join(b, "images-clean.pdf"))
        names = ("author", "mathpix", "ours", "blob2tex")
        for s, src in zip(names, ("right", "wrong", "right", "empty")):
            shutil.copy(os.path.join(self.tmp.name, src + ".pdf"), os.path.join(b, s + ".pdf"))
        with open(os.path.join(b, "rows.tsv"), "w", newline="") as fh:
            w = csv.writer(fh, delimiter="\t", lineterminator="\n")
            w.writerow(["page", "img_name", "sources"] + [s + k for s in names for k in ("_status", "_reason")] + ["face"])
            for n in (1, 2, 3):
                w.writerow([n, "born-%04d" % n, ",".join(names)] + ["ok", ""] * 3 + ["not_compiled", "x"] + ["cm"])
        work = os.path.join(self.tmp.name, "work-born")
        os.makedirs(work, exist_ok=True)
        rows = F.batch_rows(b, work)
        self.assertEqual([r["source"] for r in rows[:4]], list(names))
        self.assertEqual(len(rows), 12)
        by = {(r["page"], r["source"]): r["residual"] for r in rows}
        self.assertEqual({by[(str(n), "blob2tex")] for n in (1, 2, 3)}, {"NA"})
        for n in ("1", "2", "3"):
            self.assertEqual(by[(n, "author")], by[(n, "ours")])            # the same PDF, the same residual
            self.assertLess(float(by[(n, "author")]), float(by[(n, "mathpix")]), n)

    def test_sources_must_agree_and_be_names(self):
        for bad in (("a,b", "a,c", "a,b"), ("a,a",) * 3, ("a,../x",) * 3):
            rows = [{"sources": v} for v in bad]
            with self.assertRaises(F.BatchError):
                F.sources(rows, "batch-x")
        self.assertEqual(F.sources([{"sources": " a, b "}] * 2), ("a", "b"))
        self.assertEqual(F.sources([{}, {"sources": ""}]), F.SOURCES)

    def test_a_refused_batch_is_named_and_the_others_still_run(self):
        """a p2t.pdf with fewer pages than rows (11 of the 1,340 T-0179 batches): the entry point names the batch
        and the C program's reason, scores the next batch, and exits 3; with no refused batch it exits 0"""
        short = self._batch("batch-0011", _pdf(self.tmp.name, "short2", self.RIGHT[:2]))
        good = self._batch("batch-0012", os.path.join(self.tmp.name, "right.pdf"))
        out = os.path.join(self.tmp.name, "both.tsv")
        p = subprocess.run([BIN, short, good, "--out", out], capture_output=True, text=True)
        self.assertEqual(p.returncode, 3, p.stderr)
        self.assertIn("refused batch-0011: inkcmp-formula:", p.stderr)
        self.assertIn("differ in pages", p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        with open(out) as fh:
            rows = list(csv.DictReader(fh, delimiter="\t"))
        self.assertEqual({r["batch"] for r in rows}, {"batch-0012"})
        self.assertEqual(len(rows), 6)
        p = subprocess.run([BIN, good, "--out", out], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("0 refused", p.stderr)


@unittest.skipUnless(HAVE and shutil.which("magick") and os.path.exists(F.INKCMP_FORMULA),
                     "needs pdflatex, gs, magick and build/inkcmp-formula")
class OneItem(unittest.TestCase):
    """the one-item call (T-0180): an image file and a LaTeX string. Its equality with T-0179's batch residuals is
    measured on real PatentME rows (20 of 20 and 5 Courier rows, work/run-files/t0180-acceptance); here: the image
    route, the ranking, the two NA reasons and the argument checks, each side."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-formulaink-one-")
        d = cls.tmp.name
        F.render(_pdf(d, "image", [FormulaInk.IMAGE[0]]), 300, os.path.join(d, "img.pgm"))
        cls.img = os.path.join(d, "img.pgm")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_right_formula_beats_a_wrong_one(self):
        right, why = F.one(self.img, FormulaInk.IMAGE[0])
        wrong, why2 = F.one(self.img, FormulaInk.IMAGE[1])
        self.assertIsNone(why); self.assertIsNone(why2)
        self.assertGreater(wrong, 2 * right)

    def test_a_png_and_a_pgm_of_one_image_agree(self):
        png = os.path.join(self.tmp.name, "img.png")
        subprocess.run(["magick", self.img, png], check=True)
        self.assertEqual(F.one(png, FormulaInk.IMAGE[0]), F.one(self.img, FormulaInk.IMAGE[0]))

    def test_na_reasons(self):
        self.assertEqual(F.one(self.img, "\\frac{1}{")[0], None)
        self.assertTrue(F.one(self.img, "\\frac{1}{")[1].startswith("not_compiled: "))
        self.assertEqual(F.one(self.img, "\\phantom{x}"), (None, "empty_rendering"))

    def test_how_a_formula_is_set(self):
        self.assertIn("\\begin{patrow}$\\displaystyle x$\\end{patrow}", F.reading_tex("x"))
        self.assertIn("\\begin{patrow}$x$\\end{patrow}", F.reading_tex("x", inline=True))
        self.assertIn("\\begin{patrow}\\patcourier$\\displaystyle x$", F.reading_tex("x", face="courier"))
        self.assertNotIn("\\patcourier$", F.reading_tex("x"))

    def test_the_command_line(self):
        p = subprocess.run([BIN, "--image", self.img, "--latex", FormulaInk.IMAGE[0]], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.strip(), F.fmt(F.one(self.img, FormulaInk.IMAGE[0])[0]))
        p = subprocess.run([BIN, "--image", self.img, "--latex", "\\phantom{x}"], capture_output=True, text=True)
        self.assertEqual((p.returncode, p.stdout.strip()), (0, "NA empty_rendering"))
        for bad in (["--image", self.img], ["--latex", "x"], [self.tmp.name, "--image", self.img, "--latex", "x"], []):
            self.assertEqual(subprocess.run([BIN] + bad, capture_output=True).returncode, 2, bad)
        p = subprocess.run([BIN, "--image", self.img + ".missing", "--latex", "x"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 2)


class FormulaInkUnits(unittest.TestCase):
    def test_resample_keeps_half_covered_ink(self):
        m = [[True, False], [False, False]]
        self.assertEqual(F.resample(m, 1, 1), [[False]])
        self.assertEqual(F.resample([[True, True], [False, False]], 1, 1), [[True]])

    def test_elastic_spacing_costs_nothing(self):
        """the same two strokes with a wider gap between them: an elastic alignment, not a fit, gives 0"""
        a = [[True, False, True]] * 12
        b = [[True, False, False, False, True]] * 12
        self.assertEqual(F.elastic(a, b), 0.0)
        bar = [[False] * 5] * 10 + [[True] * 5] + [[False] * 5]     # a rule, more than TOL rows from most ink
        self.assertGreater(F.elastic(a, bar), 0.3)

    def test_scale_term(self):
        self.assertEqual(F.scale_term(50, 100), 0.0)                       # the image's type size: free
        self.assertAlmostEqual(F.scale_term(200, 100), F.SCALE_WEIGHT * math.log(4))
        self.assertAlmostEqual(F.scale_term(25, 100), F.scale_term(100, 100))   # smaller and larger alike

    def test_read_pgm_stream(self):
        data = b"P5\n2 1\n255\n\x00\xff" + b"P5 # c\n1 1 255 \x00"
        p, at = F.read_pgm(data)
        self.assertEqual(p, (2, 1, b"\x00\xff"))
        q, at = F.read_pgm(data, at)
        self.assertEqual(q, (1, 1, b"\x00"))
        self.assertEqual(F.read_pgm(data, at), (None, len(data)))
