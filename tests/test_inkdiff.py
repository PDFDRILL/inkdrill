"""INKDIFF-01 acceptance tests — the ten cases of the third audit.

Every case renders real TeX (xelatex + ghostscript) into original.png and
candidate.png, runs the diff, and asserts blob IDs, kinds, roles and
bounding boxes. A distance number is never the assertion.
"""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

TOOLS = pathlib.Path(__file__).resolve().parents[1] / 'tools'
sys.path.insert(0, str(TOOLS))
import inkdiff as K  # noqa: E402

# NOTE: this machine's standalone.cls + display math is broken (kernel/fmt
# mismatch: `\[` fails under standalone but works under article). Tests use
# article and trim the PNG; inkdiff normalizes to the ink extent anyway.
PRE = (r"\documentclass[12pt]{article}" "\n"
       r"\usepackage{amsmath}\usepackage{graphicx}" "\n"
       r"\pagestyle{empty}\begin{document}" "\n")


def render(latex, dpi=300):
    d = pathlib.Path(tempfile.mkdtemp(prefix='inkdiff-test-'))
    (d / 'f.tex').write_text(PRE + latex + "\n\\end{document}\n")
    subprocess.run(['xelatex', '-interaction=nonstopmode', 'f.tex'],
                   cwd=d, capture_output=True, timeout=120, check=True)
    png = d / 'f.png'
    subprocess.run(['gs', '-q', '-dNOPAUSE', '-dBATCH', '-sDEVICE=pnggray',
                    f'-r{dpi}', f'-sOutputFile={png}', d / 'f.pdf'],
                   check=True, timeout=120)
    subprocess.run(['magick', str(png), '-trim', '+repage',
                    '-bordercolor', 'white', '-border', '12', str(png)],
                   check=True, timeout=60)
    return png


def diff_of(a, b):
    return K.diff(K.tree_for_png(a), K.tree_for_png(b))


class TestInkdiff(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cache = {}

    def render_cached(self, key, latex, dpi=300):
        if key not in self.cache:
            self.cache[key] = render(latex, dpi)
        return self.cache[key]

    def semantic(self, res):
        c = res['counts']
        return c['missing'] + c['additional'] + c['substituted']

    def test_01_identical_image_no_differences(self):
        p = self.render_cached('same', r"\[ E = m c^{2} \]")
        res = diff_of(p, p)
        self.assertEqual(self.semantic(res), 0)
        self.assertGreater(res['counts']['matched'], 5)

    def test_02_translated_no_semantic_differences(self):
        a = self.render_cached('t1', r"\[ \alpha + \beta = \gamma \]")
        b = render(r"\hspace{25mm}\[ \alpha + \beta = \gamma \]")
        res = diff_of(a, b)
        self.assertEqual(self.semantic(res), 0, res['differences'])

    def test_03_different_dpi_normalized(self):
        # 400 vs 600: both rasterizations keep hairlines; 300 dpi makes a
        # 2px fraction bar vanish, which is a rasterizer limit, not a
        # normalization failure
        latex = r"\[ \int_0^1 x^{2}\,dx = \tfrac{1}{3} \]"
        a = render(latex, dpi=400)
        b = render(latex, dpi=600)
        res = diff_of(a, b)
        self.assertEqual(self.semantic(res), 0, res['differences'])

    def test_04_different_font_shape_only(self):
        latex = r"\[ A = \pi r^{2} \]"
        a = self.render_cached('font-cm', latex)
        b = render("\\renewcommand{\\familydefault}{\\sfdefault}\n"
                   r"\[ A = \pi r^{2} \]")
        res = diff_of(a, b)
        # shape differences may be reported, transcription is NOT declared:
        self.assertEqual(res['counts']['missing'], 0, res['differences'])
        self.assertEqual(res['counts']['additional'], 0, res['differences'])
        for d in res['differences']:
            self.assertEqual(d['kind'], 'shape_conflict')
            self.assertIn('NOT proof', d['note'])

    def test_05_missing_superscript_located(self):
        a = self.render_cached('sup-y', r"\[ x = a^{n} + b \]")
        b = self.render_cached('sup-n', r"\[ x = a + b \]")
        res = diff_of(a, b)
        miss = [d for d in res['differences'] if d['kind'] == 'missing']
        self.assertTrue(miss, res['differences'])
        sup = [d for d in miss if d['role'] == 'superscript']
        self.assertTrue(sup, [d['role'] for d in miss])
        bb = sup[0]['bbox_original']
        self.assertLess(bb[1], 60, 'superscript bbox must sit high: %s' % bb)
        self.assertTrue(sup[0]['original_ids'])

    def test_06_plus_to_minus_same_counts(self):
        a = self.render_cached('plus', r"\[ p + q = r \]")
        b = self.render_cached('minus', r"\[ p - q = r \]")
        res = diff_of(a, b)
        sub = [d for d in res['differences'] if d['kind'] == 'shape_conflict']
        self.assertEqual(len(sub), 1, res['differences'])
        self.assertEqual(self.semantic(res) - len(sub), 0)
        self.assertTrue(sub[0]['original_ids'] and sub[0]['candidate_ids'])
        self.assertGreater(sub[0]['distance'], 0.0)

    def test_07_missing_operand_resynchronizes(self):
        a = self.render_cached('full-op', r"\[ a + b = c \]")
        b = self.render_cached('cut-a', r"\[ + b = c \]")
        res = diff_of(a, b)
        self.assertGreaterEqual(res['counts']['missing'], 1)
        self.assertGreaterEqual(res['counts']['matched'], 3,
                                'b, =, c must resynchronize: %s' % res['counts'])

    def test_08_missing_matrix_row_located(self):
        rows = lambda n: (r"\[ \begin{bmatrix} " +
                          " \\\\ ".join(r"\frac{%d}{7} & \frac{%d}{7}" % (2 * i + 1, 2 * i + 2)
                                        for i in range(n)) +
                          r" \end{bmatrix} \]")
        a = render(rows(5))
        b = render(rows(4))
        res = diff_of(a, b)
        miss = [d for d in res['differences'] if d['kind'] == 'missing']
        self.assertGreaterEqual(len(miss), 2, res['differences'])
        ys = [d['bbox_original'][1] for d in miss]
        self.assertLess(max(ys) - min(ys), 260,
                        'missing blobs must cluster in ONE row band: %s' % ys)

    def test_09_equation_number_is_label_not_math(self):
        a = self.render_cached('nolabel', r"\[ E = m c^{2} \]")
        b = render(r"\[ E = m c^{2} \qquad (12) \]")
        res = diff_of(a, b)
        add = [d for d in res['differences'] if d['kind'] == 'additional']
        self.assertTrue(add, res['differences'])
        self.assertEqual(add[0]['role'], 'label',
                         [d['role'] for d in add])

    def test_10_touching_glyphs_one_to_many(self):
        # algorithmic unit: one candidate blob covering two originals
        A = [dict(id=1, x0=0, y0=40, x1=20, y1=60, cx=10, cy=50, area=400, holes=0),
             dict(id=2, x0=26, y0=40, x1=46, y1=60, cx=36, cy=50, area=400, holes=0)]
        B = [dict(id=7, x0=0, y0=40, x1=46, y1=60, cx=23, cy=50, area=800, holes=0)]
        ops = K.align_row(A, B)
        kinds = [(op, [a['id'] for a in ag], [b['id'] for b in bg])
                 for op, ag, bg in ops]
        self.assertIn(('merge', [1, 2], [7]), kinds, kinds)

    def test_11_outputs_exist_and_are_joinable(self):
        a = self.render_cached('sup-y', r"\[ x = a^{n} + b \]")
        b = self.render_cached('sup-n', r"\[ x = a + b \]")
        d = pathlib.Path(tempfile.mkdtemp())
        res = diff_of(a, b)
        # ids referenced in diff.json exist in the trees
        ta, tb = K.tree_for_png(a), K.tree_for_png(b)
        ia = {r['id'] for r in ta['regions']}
        ib = {r['id'] for r in tb['regions']}
        for x in res['differences']:
            self.assertTrue(all(i in ia for i in x.get('original_ids', [])))
            self.assertTrue(all(i in ib for i in x.get('candidate_ids', [])))
        K.diff_svg(ta, tb, res, d / 'diff.svg')
        self.assertTrue((d / 'diff.svg').read_text().startswith('<svg'))
        (d / 'diff.json').write_text(json.dumps(res))


if __name__ == '__main__':
    unittest.main(verbosity=2)
