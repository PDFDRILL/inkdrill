"""synth: G1 every glyph and bar in the truth, every ink pixel owned and inside its owner's box; G2 the owner rule;
G3 each formula's mexpr leaves are exactly its glyphs and bars; G4 the seed decides the bytes. Pages at 100 dpi
(850 x 1100 px) keep the suite fast; the geometry is the same code at every dpi."""
import os
import random
import unittest

from inkdrill import aarender as A
from inkdrill import latexmath as L
from inkdrill import synth as S
from inkdrill import synthtext as ST
from inkdrill import texline as TL
from inkdrill import texmath as X
from inkdrill import texpage as P

DPI = 100
_OL = {}


def page(seed):
    if seed not in _OL:
        _OL[seed] = S.build(seed, DPI, S.Outlines(DPI))
    return _OL[seed]


def chars(box, out):
    """an independent count of the glyphs TeX set: every Char in the item boxes, by recursion"""
    for n in box.list:
        if isinstance(n, X.Char): out.append(n)
        elif isinstance(n, X.Box): chars(n, out)
    return out


def leaves(n, gl, rl):
    if n["kind"] == "SYM": gl += n["glyphs"]
    if n["kind"] == "FRAC" and n["rule"] is not None: rl.append(n["rule"])
    for c in n["kids"]: leaves(c["node"], gl, rl)
    return gl, rl


class G1_Truth(unittest.TestCase):
    def test_every_glyph_tex_set_has_one_record(self):
        r = random.Random(3)
        pg = S.compose(r, "en")
        want = sum(len(chars(it[1], [])) for it in pg.items)
        glyphs, rules, _, _ = S.place(pg, S.Outlines(DPI))
        self.assertEqual(len(glyphs), want)
        self.assertGreater(want, 1000)

    def test_every_ink_pixel_is_owned_and_inside_its_owners_box(self):
        truth, w, h, clean, _, own = page(1)
        g, rl = truth["glyphs"], truth["rules"]
        boxes = [x["ink_px"] for x in g] + [x["box_px"] for x in rl]
        unowned = outside = 0
        for i in range(w * h):
            o = own[i]
            if clean[i] <= 127 and not o: unowned += 1
            if o:
                b, x, y = boxes[o - 1], i % w, i // w
                if not (x + 1 > b[0] and x < b[2] and y + 1 > b[1] and y < b[3]): outside += 1
        self.assertEqual((unowned, outside), (0, 0))
        ink = sum(1 for c in clean if c <= 127)
        self.assertEqual(sum(x["ink_px_count"] for x in g + rl), ink)       # each ink pixel owned exactly once
        self.assertGreater(sum(x["ink_px_count"] > 0 for x in g), 0.95 * len(g))

    def test_the_glyph_record_carries_the_agreed_fields(self):
        truth = page(1)[0]
        keys = {"ink_px", "adv_px", "origin_px", "label", "name", "tex", "font", "size_pt", "face", "mode", "cmd",
                "line", "formula", "ink_px_count", "shared_px_count"}
        self.assertEqual(set(truth["glyphs"][0]), keys)
        self.assertEqual(set(truth["lines"][0]), {"box_px", "baseline_px", "glyphs", "latex", "formulas", "column"})
        self.assertEqual(truth["page"]["frame"]["origin"], "top-left")
        modes = {x["mode"] for x in truth["glyphs"]}; faces = {x["face"] for x in truth["glyphs"]}
        self.assertEqual((modes, faces), ({"text", "math"}, {"upright", "italic"}))
        self.assertIn("\\mathrm", {x["cmd"] for x in truth["glyphs"]} | {x["cmd"] for x in page(2)[0]["glyphs"]})

    def test_a_line_is_filled_with_the_largest_prefix_that_fits(self):
        toks = ST.tokens(random.Random(9), "en", 24)
        for w in (S.Geo().width, S.Geo("a4", 2).width):
            k = S.fill(toks, True, w)
            self.assertTrue(S._fits(toks, k, True, w))
            self.assertFalse(S._fits(toks, k + 1, True, w))


class Layout(unittest.TestCase):
    def test_justified_lines_end_at_the_right_margin(self):
        truth = page(1)[0]
        g = S.Geo()
        right = (g.left[0] + g.width) * DPI / 72.27 / S.PT
        ends = [max(truth["glyphs"][k]["adv_px"][2] for k in ln["glyphs"]) for ln in truth["lines"] if ln["glyphs"]]
        at = sum(abs(e - right) < 0.05 for e in ends)
        self.assertGreater(at, len(ends) // 2)
        self.assertTrue(all(e < right + 0.05 for e in ends))

    def test_every_line_stays_inside_the_text_height(self):
        k = DPI / 72.27 / S.PT
        for seed in (1, 2, 3):
            t = page(seed)[0]
            g = S.Geo()
            bottom = max(ln["box_px"][3] for ln in t["lines"])
            self.assertLessEqual(bottom, (g.top + g.height + S.MAXDEPTH) * k + 1)
            self.assertGreater(bottom, (g.top + g.height * 0.8) * k)

    def test_justified_lines_are_rarely_looser_than_texs_badness_800(self):
        for geo in (S.Geo(), S.Geo("a4", 2)):
            pg = S.compose(random.Random(7), "en", geo)
            just = [it[1] for it in pg.items if it[0] == "line" and it[1].glue and it[1].glue[0] > 0]
            loose = sum(b.glue[2] > S.LOOSE for b in just)
            self.assertLess(loose, 0.03 * len(just) + 1, (loose, len(just)))
            self.assertGreater(len(just), 10)

    def test_a_display_has_its_skip_above_and_below(self):
        pg = S.compose(random.Random(1), "en")
        kinds = [it[0] for it in pg.items]
        self.assertIn("display", kinds)
        for i, it in enumerate(pg.items[1:], 1):
            if it[5] != pg.items[i - 1][5]: continue                    # a column's top: the glue above vanishes
            if it[0] == "display" or (kinds[i - 1] in ("display", "drow") and it[0] != "drow"):
                self.assertGreaterEqual(it[4], S.DISPSKIP)
            if it[0] == "drow":
                self.assertLess(it[4], S.DISPSKIP)

    def test_blocks_span_rows_and_keep_every_row_on_the_page(self):
        seen = set()
        for seed in range(1, 13):
            t = page(seed)[0]
            for fm in t["formulas"]:
                if fm["latex"].startswith("\\begin"):
                    env = fm["latex"][7:fm["latex"].index("}")]
                    self.assertEqual(fm["lines"], list(range(fm["lines"][0], fm["lines"][0] + len(fm["lines"]))))
                    self.assertGreater(len(fm["lines"]), 1)
                    self.assertEqual(fm["mexpr"]["kind"], "GRID")
                    rows = sum(c["role"] == "rowend" for c in fm["mexpr"]["kids"])
                    self.assertEqual(rows, len(fm["lines"]))
                    if fm["number"]:
                        ln = t["lines"][fm["lines"][-1]]
                        self.assertTrue(set(fm["number"]["glyphs"]) <= set(ln["glyphs"]))
                        seen.add(env + " numbered")
                    seen.add(env)
                    def line(r, end):
                        k = r.get(end, r.get(end + "_rule"))
                        return (t["glyphs"] if end in r else t["rules"])[k]["line"]
                    across = [r for r in fm["relations"] if r["rel"] == "below" and
                              line(r, "from") != line(r, "to")]
                    self.assertGreaterEqual(len(across), len(fm["lines"]) - 1, fm["latex"])
        self.assertTrue({"aligned", "multline", "aligned numbered", "multline numbered"} <= seen, seen)

    def test_no_structure_node_is_empty(self):
        """amsmath's {} before a right cell sets nothing and must leave no node (its head would cut relations); an
        empty CELL is grid structure and stays"""
        def walk(n, role):
            if role not in ("rowend", "cell"):                  # an aligned row's empty left cell keeps its column
                self.assertTrue(n["kind"] == "SYM" or n["kids"], n)
            for c in n["kids"]: walk(c["node"], c["role"])
        for seed in range(1, 13):
            for fm in page(seed)[0]["formulas"]: walk(fm["mexpr"], None)

    def test_a_multline_number_follows_its_row_by_a_quad(self):
        k = DPI / 72.27 / S.PT
        n = 0
        for seed in range(1, 13):
            t = page(seed)[0]
            for fm in t["formulas"]:
                if fm["latex"].startswith("\\begin{multline}") and fm["number"]:
                    last = t["lines"][fm["lines"][-1]]["glyphs"]
                    body = [g for g in last if g in set(fm["glyphs"])]
                    gap = t["glyphs"][fm["number"]["glyphs"][0]]["adv_px"][0] - max(t["glyphs"][g]["adv_px"][2] for g in body)
                    self.assertGreaterEqual(gap, S.QUAD * k - 0.01); n += 1
                    self.assertLess(gap, S.QUAD * k + 3 * S.PT * k)
        self.assertGreater(n, 0)

    def test_aligned_rows_share_the_relations_column(self):
        for seed in range(1, 6):
            t = page(seed)[0]
            for fm in t["formulas"]:
                if fm["latex"].startswith("\\begin{aligned}"):
                    xs = []
                    for i in fm["lines"]:
                        g = [k for k in t["lines"][i]["glyphs"] if t["glyphs"][k]["tex"] in ("=", "<", ">", "\\le", "\\ge", "\\approx")]
                        xs.append(t["glyphs"][g[0]]["origin_px"][0] if g else None)
                    first = [x for x in xs if x is not None]
                    self.assertTrue(first and max(first) - min(first) < 0.5, (fm["latex"], xs))


class G2_Owner(unittest.TestCase):
    def test_the_larger_coverage_wins_and_a_tie_goes_to_the_lower_index(self):
        a = [[(0, 0), (3, 0), (3, 3), (0, 3)]]
        b = [[(2.5, 0), (6, 0), (6, 3), (2.5, 3)]]
        clean = A.scan(A.coverage(a + b, 6, 3), 6, 3, 1, S.CLEAN)
        own, ink, shared = S.owners([a, b], clean, 6, 3)
        self.assertEqual(own[2], 1)                      # a covers all of x=2, b half of it
        own2, _, _ = S.owners([b, a], clean, 6, 3)
        self.assertEqual(own2[2], 2)
        c = [[(0, 0), (3, 0), (3, 3), (0, 3)]]
        own3, ink3, shared3 = S.owners([a, c], clean, 6, 3)
        self.assertEqual(own3[0], 1)
        self.assertEqual((ink3[0], ink3[1], shared3[0], shared3[1]), (9, 0, 9, 9))
        self.assertEqual((ink[0], ink[1], shared[0], shared[1]), (9, 9, 3, 3))


class G3_Formulas(unittest.TestCase):
    def test_mexpr_leaves_are_exactly_each_formulas_glyphs_and_bars(self):
        for seed in (1, 2):
            truth = page(seed)[0]
            for fm in truth["formulas"]:
                gl, rl = leaves(fm["mexpr"], [], [])
                self.assertEqual((sorted(gl), sorted(rl)), (fm["glyphs"], fm["rules"]), fm["latex"])
                if fm["number"]:
                    self.assertTrue(fm["number"]["glyphs"])
                    self.assertFalse(set(fm["number"]["glyphs"]) & set(fm["glyphs"]))

    def test_every_relation_occurs_and_bars_are_endpoints(self):
        rels, bar = set(), set()
        for seed in (1, 2, 3):
            for fm in page(seed)[0]["formulas"]:
                for r in fm["relations"]:
                    rels.add(r["rel"]); bar |= {"from_rule", "to_rule"} & set(r)
        self.assertEqual(rels, {"right", "sub", "sup", "above", "below"})
        self.assertEqual(bar, {"from_rule", "to_rule"})

    def test_formulas_are_numbered_in_reading_order(self):
        t = page(1)[0]
        first = [min(t["formulas"][f]["glyphs"]) for f in range(len(t["formulas"]))]
        self.assertEqual(first, sorted(first))
        order = []
        for ln in t["lines"]:
            order += [f for f in ln["formulas"] if not order or order[-1] != f]     # a block is on each of its rows
        self.assertEqual(order, list(range(len(t["formulas"]))))

    def test_a_display_operators_limits_are_below_and_above_it(self):
        ops = {"\\sum", "\\prod", "\\bigcup", "\\bigcap", "\\lim"}
        seen = set()
        for seed in (1, 2, 3):
            t = page(seed)[0]
            for fm in t["formulas"]:
                for r in fm["relations"]:
                    if "from" in r and t["glyphs"][r["from"]]["tex"] in ops and fm["kind"] == "display":
                        seen.add(r["rel"])
        self.assertTrue({"below"} <= seen and not seen & {"sub", "sup"}, seen)


class G4_Seed(unittest.TestCase):
    def test_the_same_seed_gives_the_same_bytes_and_another_differs(self):
        a = S.build(1, DPI, S.Outlines(DPI))
        b = page(1)
        self.assertEqual((a[3], a[4], a[5].tobytes()), (b[3], b[4], b[5].tobytes()))
        self.assertNotEqual(a[4], page(2)[4])


class Models(unittest.TestCase):
    def test_ibm1_is_a4_at_its_own_dpi_with_white_paper(self):
        t, w, h, clean, scan, own = S.build(4, 175, S.Outlines(175), "ibm1")
        self.assertEqual((w, h), (1447, 2047))
        self.assertEqual((t["page"]["paper"], t["page"]["noise"]["model"], t["page"]["noise"]["jpeg"]), ("a4", "ibm1", 92))
        g = S.Geo("a4")
        right = (g.left[0] + g.width) * 175 / 72.27 / S.PT
        ends = [max(t["glyphs"][k]["adv_px"][2] for k in ln["glyphs"]) for ln in t["lines"] if ln["glyphs"]]
        self.assertTrue(all(e < right + 0.05 for e in ends) and any(abs(e - right) < 0.05 for e in ends))
        self.assertEqual(sorted(scan[:w])[w // 2], 255)
        self.assertEqual(sum(x["ink_px_count"] for x in t["glyphs"] + t["rules"]), sum(1 for c in clean if c <= 127))


class Geometry(unittest.TestCase):
    def test_the_numbers_are_latexs(self):
        """pdflatex's article 10pt, recorded in sp (ALGORITHM.md): 1in + \\oddsidemargin, 1in + \\topmargin + 37pt"""
        g = S.Geo("letter", 1)
        self.assertEqual((g.left, g.top, g.width, g.height), ([4736286 + 62 * S.PT], 4736286 + 53 * S.PT, 345 * S.PT,
                                                             550 * S.PT))
        g = S.Geo("a4", 2)
        self.assertEqual((g.left, g.width, g.height), ([4736286, 4736286 + 231 * S.PT], 221 * S.PT, 598 * S.PT))
        self.assertEqual(S.Geo("letter", 2).width * 2 + S.COLUMNSEP, 469 * S.PT)

    def test_a_columns_first_baseline_is_topskip_below_the_top(self):
        pg = S.compose(random.Random(5), "en", S.Geo("letter", 2))
        firsts = [it for i, it in enumerate(pg.items) if i == 0 or it[5] != pg.items[i - 1][5]]
        self.assertEqual(len(firsts), 2)
        for it in firsts:
            self.assertEqual(it[4], max(S.TOPSKIP - it[1].h, 0))

    def test_a_column_ends_by_texs_page_rule(self):
        g = S.Geo("letter", 2)
        pg = S.compose(random.Random(6), "en", g)
        for c in (0, 1):
            its = [it for it in pg.items if it[5] == c]
            total = sum(it[4] + it[1].h for it in its) + sum(it[1].d for it in its[:-1])
            self.assertLessEqual(total + max(0, its[-1][1].d - S.MAXDEPTH), g.height)
            self.assertGreater(total, g.height - 60 * S.PT)


class TwoColumns(unittest.TestCase):
    def test_no_ink_crosses_the_gutter_and_reading_goes_column_by_column(self):
        g = S.Geo("letter", 2)
        k = DPI / 72.27 / S.PT
        for seed in (1, 2, 3):
            t = S.build(seed, DPI, S.Outlines(DPI), columns=2)[0]
            cols = [ln["column"] for ln in t["lines"]]
            self.assertEqual(cols, sorted(cols))
            self.assertEqual(set(cols), {0, 1})
            for ln in t["lines"]:
                c = ln["column"]
                lo, hi = g.left[c] * k, (g.left[c] + g.width) * k
                for kk in ln["glyphs"]:
                    a, b = t["glyphs"][kk]["adv_px"], t["glyphs"][kk]["ink_px"]
                    self.assertTrue(lo - 0.01 <= a[0] and a[2] <= hi + 0.01, (ln["latex"], t["glyphs"][kk]["label"]))
                    self.assertTrue(lo - 3 <= b[0] and b[2] <= hi + 3, (ln["latex"], t["glyphs"][kk]["label"]))
            self.assertEqual(t["page"]["columns"], 2)


class Guards(unittest.TestCase):
    def test_an_overfull_display_is_refused_and_a_fitting_one_kept(self):
        pg, wide = S.Page(), " + ".join("x_{%d}" % i for i in range(40))
        self.assertIsNone(S._display_box(pg, wide, None, S.Geo("a4", 2).width))
        self.assertIsNotNone(S._display_box(pg, "x + y", 3, S.Geo("a4", 2).width))
        self.assertIsNone(S._block_box(pg, "multline", [wide, "+ y"], None, S.Geo("a4", 2).width))
        self.assertIsNotNone(S._block_box(pg, "multline", ["x = y", "+ z"], 4, S.Geo("a4", 2).width))
        self.assertIsNone(S._block_box(pg, "aligned", [(wide, "= y")], None, S.Geo("a4", 2).width))

    def test_the_always_on_checks_count_what_they_guard(self):
        t, w, h, clean, scan, own = page(1)
        self.assertEqual((t["page"]["checks"]["ink_unowned"], t["page"]["checks"]["outside_column"]), (0, 0))
        geo, k = S.Geo(), DPI / 72.27 / S.PT
        moved = [dict(g) for g in t["glyphs"]]
        b = moved[0]["adv_px"]
        moved[0]["adv_px"] = [b[0] + 600, b[1], b[2] + 600, b[3]]          # across the right margin only
        moved[1]["ink_px_count"] += 5
        lines = t["lines"] + [dict(t["lines"][0], glyphs=[])]
        c = S.checks(moved, t["rules"], lines, clean, geo, k)
        self.assertEqual((c["ink_unowned"], c["outside_column"], c["empty_lines"]), (-5, 1, 1))
        self.assertEqual(t["page"]["checks"]["empty_lines"], 0)

    def test_a_line_nothing_fits_is_drawn_again(self):
        """set3 p0082 (seed 300090, a4, two columns): an inline formula wider than the indented column left an empty
        line; it is now drawn again, and every line has glyphs"""
        t = S.build(300090, 175, S.Outlines(175), "ibm1", 2)[0]
        self.assertTrue(all(ln["glyphs"] and ln["latex"] for ln in t["lines"]))
        self.assertEqual(t["page"]["checks"]["empty_lines"], 0)
        real, n = S.fill, [0]
        try:
            S.fill = lambda *a: 0
            self.assertIsNone(S._line(S.Page(), random.Random(1), "en", True, False, True, S.Geo().width))
        finally:
            S.fill = real

    def test_an_fs_hook_past_the_margin_is_not_a_crossing(self):
        """the class that raised the guard falsely: a justified line ending in f (set3 seed 300011, 175 dpi)"""
        t = S.build(300011, 175, S.Outlines(175), "ibm1", 2)[0]
        g, k = S.Geo("a4", 2), 175 / 72.27 / S.PT
        over = [x for x in t["glyphs"] if x["ink_px"][2] > (g.left[1] + g.width) * k + 1]
        self.assertTrue(over and all(x["label"] == "f" for x in over))
        self.assertEqual(t["page"]["checks"]["outside_column"], 0)

    def test_build_refuses_a_page_that_breaks_a_check(self):
        real = S.checks
        try:
            for key in ("ink_unowned", "outside_column", "empty_lines"):
                S.checks = lambda *a, key=key: dict(real(*a), **{key: 1})
                with self.assertRaises(ValueError, msg=key):
                    S.build(1, DPI, S.Outlines(DPI))
        finally:
            S.checks = real
        self.assertEqual(S.build(1, DPI, S.Outlines(DPI))[0]["page"]["checks"]["outside_column"], 0)

    def test_column_two_starts_at_the_top(self):
        t = S.build(1, DPI, S.Outlines(DPI), columns=2)[0]
        first = [ln for i, ln in enumerate(t["lines"]) if i == 0 or ln["column"] != t["lines"][i - 1]["column"]]
        self.assertEqual(len(first), 2)
        self.assertLess(abs(first[0]["baseline_px"] - first[1]["baseline_px"]), 10)


class SpaceGlue(unittest.TestCase):
    def test_interword_glue_prints_as_tex_printed_it(self):
        """§1044 against pdfTeX's own listing (tests/fixtures/texpage-shipped.txt): sf 1000, 999 (a capital),
        1250 (a comma), 1500 (a semicolon), 3000 (a full stop)"""
        with open("tests/fixtures/texpage-shipped.txt", encoding="latin-1") as fh:
            log = fh.read()
        f = TL.font()
        for sf in (1000, 999, 1250, 1500, 3000):
            self.assertIn(P._glue(TL.space_glue(f, sf)) + "\n", log, sf)


if __name__ == "__main__":
    unittest.main()


class Glyphs(unittest.TestCase):
    """--mix glyphs: the confusable pairs (1/i/l, tilde/bar, >=/2, upright/italic d e i p) in context, exact labels"""
    @classmethod
    def setUpClass(cls):
        cls.pages = [S.build(s, 175, S.Outlines(175), "ibm1", 1, "glyphs")[0] for s in (600019, 600020)]

    def test_every_pair_class_fires(self):
        seen = {(g["tex"], g["cmd"] or "") for t in self.pages for g in t["glyphs"] if g["mode"] == "math"}
        want = {("1", ""), ("i", ""), ("l", ""), ("l", "\\mathrm"), ("i", "\\mathrm"), ("\\tilde", ""), ("\\bar", ""),
                ("\\ge", ""), ("2", ""), ("d", ""), ("d", "\\mathrm"), ("e", ""), ("e", "\\mathrm"), ("p", ""),
                ("p", "\\mathrm")}
        self.assertEqual(want - seen, set())

    def test_ge_stands_before_a_2(self):
        """the >= / 2 pair in context: a relation glyph directly followed by a 2 in the same formula"""
        n = sum(1 for t in self.pages for a, b in zip(t["glyphs"], t["glyphs"][1:])
                if a["tex"] == "\\ge" and b["tex"] == "2" and a["formula"] == b["formula"] is not None)
        self.assertGreaterEqual(n, 10)

    def test_an_accent_is_an_accent_node_above_its_base(self):
        n = 0
        for t in self.pages:
            for f in t["formulas"]:
                stack = [f["mexpr"]]
                while stack:
                    m = stack.pop(); stack += [k["node"] for k in m["kids"]]
                    if m["kind"] != "ACCENT": continue
                    base, acc = (k["node"] for k in m["kids"])
                    self.assertEqual([k["role"] for k in m["kids"]], ["base", "accent"])
                    self.assertEqual((acc["kind"], acc["label"]), ("SYM", m["label"]))
                    a = acc["glyphs"][0]
                    self.assertEqual(t["glyphs"][a]["tex"], m["label"])
                    self.assertTrue(any(r.get("to") == a and r["rel"] == "above" for r in f["relations"]))
                    ab, bb = t["glyphs"][a]["ink_px"], t["glyphs"][base["glyphs"][0]]["ink_px"]
                    self.assertLess(ab[3], bb[3])                           # the accent's ink ends above the base's
                    n += 1
        self.assertGreater(n, 20)

    def test_an_accent_overhanging_the_margin_is_not_a_crossing(self):
        """glyphs seed 600019: a \\hat over v ends a justified line; its advance passes the margin by 0.5 px"""
        t = self.pages[0]
        g, k = S.Geo("a4", 1), 175 / 72.27 / S.PT
        over = [x for x in t["glyphs"] if x["adv_px"][2] > (g.left[0] + g.width) * k + 0.01]
        self.assertTrue(over and all(x["tex"] in L.ACCENTS for x in over))
        self.assertEqual(t["page"]["checks"]["outside_column"], 0)


class Times(unittest.TestCase):
    """--text times (\\usepackage{times}): Times text drawn through its virtual font, CM maths"""
    @classmethod
    def setUpClass(cls):
        cls.t = S.build(700000, 175, S.Outlines(175), "ibm1", 1, "prose", "times")[0]

    def test_text_is_ptmr8t_and_maths_cm(self):
        fonts = {(g["mode"], g["font"][:4]) for g in self.t["glyphs"]}
        self.assertIn(("text", "ptmr"), fonts)
        self.assertFalse({f for m, f in fonts if m == "text"} - {"ptmr"})
        self.assertFalse({f for m, f in fonts if m == "math"} & {"ptmr"})
        self.assertEqual(self.t["page"]["text"], "times")
        self.assertEqual({k: self.t["page"]["checks"][k] for k in ("ink_unowned", "outside_column", "empty_lines")},
                         {"ink_unowned": 0, "outside_column": 0, "empty_lines": 0})

    def test_every_line_is_measured_in_the_pages_fonts(self):
        """a line measured in other fonts than it is set in overflows: set6 seed 600025 (mathptmx, two columns) ran
        1 pt into the gutter when inline maths was measured in CM and set in mathptmx"""
        real, seen = S.fill, set()
        try:
            S.fill = lambda toks, indent, width, text="ecrm1000", math="cm": (seen.add((text, math))
                                                                               or real(toks, indent, width, text, math))
            S.build(700001, 175, S.Outlines(175), "ibm1", 1, "prose", "times")
            S.build(700001, 175, S.Outlines(175), "ibm1", 1, "prose", "mathptmx")
        finally:
            S.fill = real
        self.assertEqual(seen, {("ptmr8t", "cm"), ("ptmr8t", "mathptmx")})
        t = S.build(600025, 175, S.Outlines(175), "ibm1", 2, "prose", "mathptmx")[0]
        self.assertEqual(t["page"]["checks"]["outside_column"], 0)

    def test_cases_columns_are_a_quad_of_the_pages_font_apart(self):
        rows = [("1", "x > 0"), ("0", "x < 0")]
        cm = S._cases_array(S.Page(), {}, rows)[1].w
        tm = S._cases_array(S.Page("ptmr8t"), {}, rows)[1].w
        self.assertEqual(tm - cm, TL.font("ptmr8t").param[6] - TL.font().param[6])
        self.assertNotEqual(tm, cm)

    def test_a_ligature_is_one_glyph_drawn_from_its_packet(self):
        """T1 ff (code 27) is one truth glyph named ff, its outline the two base fs (ptmr8t.vf: f, -0.25 pt, f)"""
        ol = S.Outlines(175)
        f = TL.font("ptmr8t")
        polys, name, label = ol.glyph(f, 27)
        one = ol._real("ptmr8r", f.size, 102)[0]
        self.assertEqual((name, label, len(polys)), ("ff", S.Outlines(175).glyph(TL.font(), 27)[2], 2 * len(one)))
        self.assertEqual(label, "ff")                               # glyphtounicode: 0066 0066, as on EC pages
        dx = polys[len(one)][0][0] - polys[0][0][0]
        want = (L._tfm("ptmr8r", f.size).info[102][0] - 16384) * ol.k
        self.assertAlmostEqual(dx, want, places=9)


class Mathptmx(unittest.TestCase):
    """--text mathptmx: Times text and maths, every maths char through a mathptmx virtual font"""
    @classmethod
    def setUpClass(cls):
        cls.t = S.build(800000, 175, S.Outlines(175), "ibm1", 1, "blocks", "mathptmx")[0]

    def test_maths_is_mathptmx_at_its_own_sizes(self):
        math = [g for g in self.t["glyphs"] if g["mode"] == "math"]
        self.assertTrue(math and all(g["font"].startswith("zptmcm7") for g in math))
        self.assertTrue({round(g["size_pt"], 3) for g in math} <= {10.0, round(484966 / 65536, 3), 6.0})
        self.assertIn(round(484966 / 65536, 3), {round(g["size_pt"], 3) for g in math})
        self.assertEqual({g["face"] for g in math if g["font"] == "zptmcm7m"}, {"italic"})
        self.assertEqual(self.t["page"]["checks"]["outside_column"] + self.t["page"]["checks"]["ink_unowned"], 0)

    def test_a_slanted_symbol_font_is_slanted(self):
        """pdftex.map: psyro is usyr.pfb with " .167 SlantFont ": each point moves by .167 times its height"""
        ol, size, code = S.Outlines(175), 655360, ord("a")       # Symbol's alpha
        up, sl = ol._real("psyr", size, code)[0], ol._real("psyro", size, code)[0]

        def area_centroid(polys):                     # flattening is adaptive: compare what a shear keeps and moves
            a = cx = cy = 0.0
            for p in polys:
                for (x0, y0), (x1, y1) in zip(p, p[1:] + p[:1]):
                    c = x0 * y1 - x1 * y0; a += c; cx += (x0 + x1) * c; cy += (y0 + y1) * c
            return a / 2, cx / (3 * a), cy / (3 * a)
        (a0, x0, y0), (a1, x1, y1) = area_centroid(up), area_centroid(sl)
        self.assertAlmostEqual(a1 / a0, 1.0, delta=0.005)                  # a shear keeps area (flattening: 0.16 %)
        self.assertAlmostEqual(y1, y0, delta=0.02)
        self.assertAlmostEqual(x1 - x0, -0.167 * y0, delta=0.02)          # y is down in px, up in the font
        self.assertGreater(abs(y0), 3)


class VirtualNames(unittest.TestCase):
    """a virtual font outside T1 is named as its encoding names the code (OML, OMS, OMX, OT1 by CM's own fonts):
    set6's zptmcm7y \\pm was named T1's ring at its code (425 such glyphs on five mathptmx pages, 0 now)"""
    def test_every_mathptmx_code_has_cms_name(self):
        ol, F, M = S.Outlines(175), L.fonts("cm"), L.fonts("mathptmx")
        for k in range(4):
            (_, fa), (_, fb) = F.f[k][0], M.f[k][0]
            n = 0
            for c in sorted(set(fa.info) & set(fb.info)):
                try: got = ol.glyph(fb, c)[1:]
                except ValueError: continue               # a code drawing a rule: refused, as before
                self.assertEqual(got, ol.glyph(fa, c)[1:], (fb.name, c)); n += 1
            self.assertGreater(n, 120)
        self.assertEqual(ol.glyph(M.f[2][0][1], 6)[2], "\u00b1")           # \pm

    def test_the_guard_is_zero_and_refuses_the_t1_reading(self):
        t = S.build(600001, 175, S.Outlines(175), "ibm1", 2, "prose", "mathptmx")[0]
        self.assertEqual(t["page"]["checks"]["misnamed"], 0)
        real = S._encoding_font
        try:
            S._encoding_font = lambda n: None
            with self.assertRaisesRegex(ValueError, "'misnamed': [1-9]"):
                S.build(600001, 175, S.Outlines(175), "ibm1", 2, "prose", "mathptmx")
        finally:
            S._encoding_font = real

    def test_t1_virtual_fonts_keep_t1_names_and_unknown_ones_raise(self):
        self.assertIsNone(S._encoding_font("ptmr8t"))
        self.assertEqual(S._encoding_font("ptmri7t"), "cmti10")
        self.assertEqual(S._encoding_font("ptmb7t"), "cmr10")
        with self.assertRaises(ValueError): S._encoding_font("ptmr8c")


class Faces(unittest.TestCase):
    """--faces: \\textbf \\textit \\emph words and \\mathbf \\mathit symbols, in CM and in mathptmx"""
    @classmethod
    def setUpClass(cls):
        cls.pages = {t: S.build(900009, 175, S.Outlines(175), "ibm1", 2, "prose", t, True)[0] for t in ("cm", "mathptmx")}

    def test_every_face_class_fires_and_the_checks_hold(self):
        for t, page in self.pages.items():
            got = {(g["mode"], g["face"]) for g in page["glyphs"]} | {g["cmd"] for g in page["glyphs"]}
            for want in (("text", "italic"), ("text", "bold"), ("math", "bold"), "\\mathbf", "\\mathit"):
                self.assertIn(want, got, (t, want))
            chk = page["page"]["checks"]
            self.assertEqual((chk["ink_unowned"], chk["outside_column"], chk["empty_lines"], chk["misnamed"]),
                             (0, 0, 0, 0), t)
            self.assertTrue(page["page"]["faces"])

    def test_a_maths_alphabet_is_set_in_its_font(self):
        want = {"cm": {"\\mathbf": "cmbx", "\\mathit": "cmti"}, "mathptmx": {"\\mathbf": "ptmb7t", "\\mathit": "ptmri7t"}}
        for t, page in self.pages.items():
            for g in page["glyphs"]:
                if g["cmd"] in want[t] and g["tex"][:1].isalnum():
                    self.assertEqual(g["font"].rstrip("0123456789"), want[t][g["cmd"]], (t, g["tex"]))

    def test_without_faces_the_page_is_version_ones(self):
        a = S.build(900009, 175, S.Outlines(175), "ibm1", 2, "prose", "cm")[0]
        b = S.build(900009, 175, S.Outlines(175), "ibm1", 2, "prose", "cm", False)[0]
        self.assertEqual(a, b)
        self.assertFalse(a["page"]["faces"])
        self.assertFalse(any(g["cmd"] in ("\\mathbf", "\\mathit") for g in a["glyphs"]))

    def test_the_name_guard_takes_a_ligature_and_flags_a_stranger(self):
        ol = S.Outlines(175)
        g = {"mode": "math", "tex": "f", "cmd": "\\mathit", "font": "cmti10", "name": "ff"}
        self.assertEqual(S.misnamed([g], ol), 0)                         # \mathit{diff}: f's ligature (§753)
        self.assertEqual(S.misnamed([dict(g, name="g")], ol), 1)
        self.assertEqual(S.misnamed([dict(g, name="f")], ol), 0)


class RendererRoute(unittest.TestCase):
    """one route: build/libaa.so draws every page; without it synth refuses rather than falling back to the Python
    loop, which rounds a few pixels apart (set6: 8-15 px per page)"""
    def test_the_route_is_recorded_and_the_python_fallback_is_gone(self):
        page = S.build(900011, 175, S.Outlines(175), "ibm1", 1, "prose", "cm")[0]
        self.assertEqual(page["page"]["renderer"], "c")
        saved = A._C
        try:
            A._C = False
            with self.assertRaises(RuntimeError): A.route()
            with self.assertRaises(RuntimeError): A.coverage([[(0, 0), (2, 0), (2, 2)]], 3, 3)
            self.assertEqual(len(A.coverage_py([[(0, 0), (2, 0), (2, 2)]], 3, 3)), 9)   # the oracle stays
        finally:
            A._C = saved
