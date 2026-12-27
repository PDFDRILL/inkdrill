"""aarender: G1 coverage is each pixel's area inside the polygons, G2 it sums to the area, G3 C equals Python;
the noise model is seeded and C equals Python byte for byte. Fixture sizes: a 10 pt glyph at 300 dpi is ~40 px tall."""
import os
import random
import unittest

from inkdrill import aarender as A

HAVE_C = bool(A._lib())


def square(x0, y0, x1, y1, ccw=False):
    p = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return p[::-1] if ccw else p


def area(p):
    return abs(sum(p[i][0] * p[(i + 1) % len(p)][1] - p[(i + 1) % len(p)][0] * p[i][1] for i in range(len(p)))) / 2


def both(polys, w, h):
    out = [A.coverage_py(polys, w, h)]
    if HAVE_C: out.append(list(A.coverage(polys, w, h)))
    return out


class G1_Coverage(unittest.TestCase):
    def test_a_pixel_aligned_square_is_exactly_one_inside_and_zero_outside(self):
        for cov in both([square(2, 1, 5, 4)], 8, 6):
            for y in range(6):
                for x in range(8):
                    self.assertAlmostEqual(cov[y * 8 + x], 1.0 if 2 <= x < 5 and 1 <= y < 4 else 0.0, places=6)

    def test_a_half_pixel_offset_gives_halves_and_quarters(self):
        for cov in both([square(1.5, 1.5, 3.5, 3.5)], 5, 5):
            self.assertAlmostEqual(cov[1 * 5 + 1], 0.25, places=6)
            self.assertAlmostEqual(cov[1 * 5 + 2], 0.5, places=6)
            self.assertAlmostEqual(cov[2 * 5 + 2], 1.0, places=6)
            self.assertAlmostEqual(cov[0], 0.0, places=6)

    def test_a_hole_wound_the_other_way_cancels(self):
        polys = [square(0, 0, 6, 6), square(2, 2, 4, 4, ccw=True)]
        for cov in both(polys, 6, 6):
            self.assertAlmostEqual(cov[3 * 6 + 3], 0.0, places=6)
            self.assertAlmostEqual(cov[0], 1.0, places=6)
            self.assertAlmostEqual(sum(cov), 32.0, places=4)

    def test_overlapping_squares_saturate_to_their_union(self):
        polys = [square(0, 0, 4, 4), square(2, 2, 6, 6)]
        for cov in both(polys, 6, 6):
            self.assertAlmostEqual(cov[3 * 6 + 3], 1.0, places=6)
            self.assertAlmostEqual(sum(cov), 28.0, places=4)

    def test_points_outside_the_canvas_are_clamped_not_written_past_it(self):
        for cov in both([square(-3, -3, 2, 2)], 4, 4):
            self.assertEqual(len(cov), 16)
            self.assertAlmostEqual(cov[0], 1.0, places=6)
            self.assertAlmostEqual(cov[2], 0.0, places=6)


class G2_SumIsArea(unittest.TestCase):
    def test_random_triangles_sum_to_their_area(self):
        r = random.Random(5)
        for _ in range(40):
            p = [(r.uniform(0.5, 30.5), r.uniform(0.5, 40.5)) for _ in range(3)]
            for cov in both([p], 32, 42):
                self.assertAlmostEqual(sum(cov), area(p), delta=1e-3 * max(1.0, area(p)))

    def test_a_thin_slanted_stroke_keeps_its_area(self):
        """a 0.4 pt hairline at 300 dpi is ~1.7 px wide: the case where a centre-sampling rasteriser drops ink"""
        p = [(1.0, 1.0), (30.0, 9.0), (30.0, 10.7), (1.0, 2.7)]
        for cov in both([p], 32, 12):
            self.assertAlmostEqual(sum(cov), area(p), delta=1e-3)


@unittest.skipUnless(HAVE_C, "build/libaa.so not built (make)")
class G3_CEqualsPython(unittest.TestCase):
    def test_random_polygons_agree_per_pixel(self):
        r = random.Random(11)
        for _ in range(30):
            polys = [[(r.uniform(-2, 26), r.uniform(-2, 22)) for _ in range(r.randint(3, 9))] for _ in range(2)]
            a, b = A.coverage_py(polys, 24, 20), A.coverage(polys, 24, 20)
            self.assertLess(max(abs(x - y) for x, y in zip(a, b)), 1e-5)

    def test_the_noise_model_is_the_same_bytes_in_c_and_python(self):
        cov = A.coverage([[(0.3, 0.2), (9.7, 1.1), (4.2, 8.8)]], 12, 10)
        self.assertEqual(A.scan(cov, 12, 10, 7), A.scan_py(list(cov), 12, 10, 7, A.SCAN1))


class Jpeg(unittest.TestCase):
    """aa_jpeg: quantisation of an 8 x 8 DCT by the IJG luminance table scaled to the quality"""
    def img(self, w, h, seed=2):
        r = random.Random(seed)
        return bytes(r.choice((0, 30, 200, 255, r.randint(0, 255))) for _ in range(w * h))

    def test_c_equals_python_byte_for_byte_at_odd_sizes(self):
        for w, h in ((21, 13), (8, 8), (17, 9)):
            img = self.img(w, h)
            for q in (1, 10, 50, 92, 100):
                self.assertEqual(A.jpeg(img, w, h, q), A.jpeg_py(img, w, h, q), (w, h, q))

    def test_quality_100_moves_no_pixel_by_more_than_one_and_a_flat_block_none(self):
        img = self.img(16, 16)
        self.assertLessEqual(max(abs(a - b) for a, b in zip(A.jpeg(img, 16, 16, 100), img)), 1)
        self.assertEqual(A.jpeg(bytes([77]) * 64, 8, 8, 92), bytes([77]) * 64)

    def test_a_quantisation_tie_rounds_half_away_from_zero_as_c_does(self):
        """a flat 129 at q50: DC 8 over the table's 16 is exactly 0.5 (Python's round() would give 0, pixel 128)"""
        for v, want in ((129, 130), (127, 126)):
            b = bytes([v]) * 64
            self.assertEqual((A.jpeg(b, 8, 8, 50)[0], A.jpeg_py(b, 8, 8, 50)[0]), (want, want))

    def test_lower_quality_loses_more(self):
        img = self.img(16, 16)
        err = [sum(abs(a - b) for a, b in zip(A.jpeg(img, 16, 16, q), img)) for q in (95, 75, 30, 5)]
        self.assertEqual(err, sorted(err))
        self.assertGreater(err[-1], 4 * err[0])

    def test_the_scaled_table_is_ijgs(self):
        self.assertEqual(A._qtable(50), list(A.JPEG_LUMA))
        self.assertEqual(A._qtable(92)[:4], [3, 2, 2, 3])
        self.assertEqual(A._qtable(1)[0], 255)

    def test_the_model_applies_it_only_when_named(self):
        cov = A.coverage([square(2, 2, 13, 13)], 16, 16)
        p = dict(A.IBM1); q = dict(p); q.pop("jpeg")
        raw = A.scan(cov, 16, 16, 3, q)
        self.assertEqual(A.scan(cov, 16, 16, 3, p), A.jpeg(raw, 16, 16, 92))
        self.assertNotEqual(A.scan(cov, 16, 16, 3, p), raw)


class Noise(unittest.TestCase):
    def test_the_seed_decides_the_bytes(self):
        cov = A.coverage([square(2, 2, 8, 8)], 10, 10)
        self.assertEqual(A.scan(cov, 10, 10, 3), A.scan(cov, 10, 10, 3))
        self.assertNotEqual(A.scan(cov, 10, 10, 3), A.scan(cov, 10, 10, 4))

    def test_the_clean_model_is_coverage_in_grey(self):
        clean = {"paper": 255.0, "ink": 0.0, "sigma": 0.0, "noise": 0.0, "speckle": 0.0}
        cov = A.coverage([square(1.5, 1, 3, 3)], 4, 4)
        self.assertEqual(list(A.scan(cov, 4, 4, 1, clean)), [int(255 - c * 255 + 0.5) for c in cov])

    def test_blur_spreads_ink_and_keeps_paper_far_away(self):
        p = {"paper": 240.0, "ink": 20.0, "sigma": 1.0, "noise": 0.0, "speckle": 0.0}
        cov = A.coverage([square(10, 10, 12, 12)], 24, 24)
        g = A.scan(cov, 24, 24, 1, p)
        self.assertEqual(g[0], 240)
        self.assertLess(g[10 * 24 + 9], 240)
        self.assertGreater(g[10 * 24 + 10], 20)


if __name__ == "__main__":
    unittest.main()
