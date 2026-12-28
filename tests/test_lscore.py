"""lscore: G1 lines by ink centre; G2 alignment of text and maths tokens; G3 exact / split / merged; G4 the counts
add up; G5 box F; G6 the truth against itself; G7 the gate. One hand-built page (72 dpi) whose formulas come from
synth's own builder; each extent case is placed on its own row."""
import collections
import json
import os
import tempfile
import unittest

from inkdrill import latexmath as L
from inkdrill import lscore as S
from inkdrill import rtscore as T
from inkdrill import synth as SY

W, H = 200, 90
#: (row, [text before], latex or None, [text after], kind)
ROWS = [(0, "ab", "x+y", "cd", "inline"),          # f0: read \(x+\) y: partial (y in text)
        (1, "", "z=1", "(1)", "display"),          # f1: a math record with \tag{1}: exact, box matched
        (2, "", "p", "", "inline"),                # f2 and f3 read in one run: both merged
        (2, "", "q", "", "inline"),
        (3, "", "a+b", "", "inline"),              # f4: read \(a\) \(+b\): split
        (4, "w", "r", "", "inline"),               # f5: read \(w r\): the text w in its run, merged
        (5, "", "s", "", "inline")]                # f6: no reader line: not reached


def tree(src):
    return SY._list(L.parse(L.tokens(src)), SY.Reg(), 0, True)


def page(rows=ROWS, setting=None):
    """setting: {formula: leaf order} to store that formula's glyphs in TeX's setting order instead of tree order;
    a "display2" row is a two-row display (multline), its first leaf on the row and the rest on the next"""
    glyphs, formulas, xs = [], [], collections.Counter()

    def put(row, d):
        x0 = 2 + 6 * xs[row]; xs[row] += 1; y0 = 2 + 14 * row
        d["ink_px"] = [x0, y0, x0 + 4, y0 + 6]; d["line"] = row
        glyphs.append(d)
        return len(glyphs) - 1

    for row, pre, src, post, kind in rows:
        for c in pre: put(row, {"mode": "text", "label": c, "tex": c, "formula": None})
        f = len(formulas)
        root = T.reader_tree(src) if kind == "display2" else tree(src)
        ls = T.leaves(root, [])
        order = (setting or {}).get(f, range(len(ls)))
        for i in order:
            n = ls[i]
            r = row + (1 if kind == "display2" and i > 0 else 0)
            n["glyphs"] = [put(r, {"mode": "math", "label": n["label"], "tex": n["label"], "formula": f})]
        ks = sorted(k for n in ls for k in n["glyphs"])
        kind = "display" if kind == "display2" else kind
        bs = [glyphs[k]["ink_px"] for k in ks]
        formulas.append({"kind": kind, "latex": src, "mexpr": root, "glyphs": ks,
                         "box_px": [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)]})
        for c in post: put(row, {"mode": "text", "label": c, "tex": c, "formula": None})
    lines = []
    for row in sorted({g["line"] for g in glyphs}):
        ks = [k for k, g in enumerate(glyphs) if g["line"] == row]
        bs = [glyphs[k]["ink_px"] for k in ks]
        lines.append({"glyphs": ks, "box_px": [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs),
                                               max(b[3] for b in bs)]})
    truth = {"page": {"dpi": 72}, "glyphs": glyphs, "formulas": formulas, "rules": [], "lines": lines}
    rg = lambda row, x0=0, x1=W: {"top_left_x": x0, "top_left_y": 14 * row, "width": x1 - x0, "height": 12}
    if rows is not ROWS: return truth, None                            # the reading below is ROWS' own
    fb = formulas[1]["box_px"]
    reading = {"pages": [{"units_frame": {"px": {"dpi": 72}}, "lines": [
        {"type": "text", "region": rg(0), "text": "ab \\(x+\\) y cd"},
        {"type": "math", "region": {"top_left_x": fb[0], "top_left_y": fb[1], "width": fb[2] - fb[0] + 2,
                                     "height": fb[3] - fb[1]}, "text": "\\[ z=1 \\tag{1} \\]"},
        {"type": "text", "region": rg(2), "text": "\\(p q\\)"},
        {"type": "text", "region": rg(3), "text": "\\(a\\) \\(+b\\)"},
        {"type": "text", "region": rg(4), "text": "\\(w r\\)"}]}]}
    return truth, reading


class Fields(unittest.TestCase):
    def setUp(self):
        self.truth, self.reading = page()
        self.sc, self.st = S.score_page(self.truth, self.reading)

    def test_every_field_fires_where_it_was_built(self):
        a = self.sc["all"]
        self.assertEqual({f: a[f] for f in S.FIELDS},
                         {"formulas": 7, "exact": 1, "split": 1, "merged": 3, "glyphs": 13, "in_math": 11, "in_text": 1,
                          "unaligned": 0, "not_reached": 1})
        self.assertEqual((self.sc["display"]["exact"], self.sc["inline"]["formulas"]), (1, 6))
        self.assertEqual((self.st["text_in_math"], self.st["text_in_inline"], self.st["text_in_display"]), (1, 1, 0))
        self.assertEqual((self.st["spans"], self.st["unparsed_spans"]), (6, 0))

    def test_the_counts_add_up(self):
        for k, c in self.sc.items():
            self.assertEqual(c["glyphs"], c["in_math"] + c["in_text"] + c["unaligned"] + c["not_reached"], k)
            self.assertLessEqual(c["exact"] + max(c["split"], c["merged"]), c["formulas"], k)

    def test_rates_and_box_f(self):
        self.assertEqual(S.rates(self.sc["all"], self.st), ["14.3", "14.3", "42.9", "84.6", "91.7", "1.000", "1.000"])
        self.assertEqual(S.rates(self.sc["display"], self.st, "display")[3:5], ["100.0", "100.0"])
        self.assertEqual(S.rates(collections.Counter(), collections.Counter()), [""] * 7)
        self.assertEqual((self.st["tp50"], self.st["tp75"]), (1, 1))

    def test_box_f_thresholds(self):
        wide = json.loads(json.dumps(self.reading))
        r = wide["pages"][0]["lines"][1]["region"]; r["width"] *= 1.5                       # IoU 16/27
        _, st = S.score_page(self.truth, wide)
        self.assertEqual((st["tp50"], st["tp75"]), (1, 0))
        r["width"] *= 2                                                                      # 16/54
        _, st = S.score_page(self.truth, wide)
        self.assertEqual(st["tp50"], 0)

    def test_the_gate(self):
        self.assertEqual((self.st["reached"], self.st["aligned"]), (17, 17))   # 21: s and the tag (1) lie in no region

    def test_no_reading(self):
        sc, st = S.score_page(self.truth, None)
        self.assertEqual((sc["all"]["not_reached"], st["boxes_reader"]), (13, 0))


class MoreCases(unittest.TestCase):
    def test_the_smallest_region_holds_a_glyph(self):
        truth, reading = page()
        big = {"type": "text", "region": {"top_left_x": 0, "top_left_y": 0, "width": W, "height": H}, "text": "z"}
        reading["pages"][0]["lines"].insert(0, big)                    # a paragraph box over every line
        sc, _ = S.score_page(truth, reading)
        self.assertEqual(sc["all"]["exact"], 1)
        self.assertEqual(sc["all"]["not_reached"], 0)                  # s now lies in the big box

    def test_tree_order_end_to_end(self):
        rows = [(0, "", "\\sum_{i}^{n} v", "", "inline")]
        truth, _ = page(rows, setting={0: [2, 0, 1, 3]})                # n, \sum, i, v: as TeX sets them
        reading = {"pages": [{"lines": [{"type": "text", "region": {"top_left_x": 0, "top_left_y": 0, "width": W,
                   "height": 12}, "text": "\\(\\sum_{i}^{n} v\\)"}]}]}
        reading["pages"][0]["units_frame"] = {"px": {"dpi": 72}}
        self.assertEqual(S.score_page(truth, reading)[0]["all"]["exact"], 1)

    def test_a_ligature_half_in_a_run_is_in_maths(self):
        rows = [(0, "", "x", "", "inline")]
        truth, _ = page(rows)
        g = truth["glyphs"]
        g.append({"mode": "text", "label": "fi", "tex": "fi", "formula": None, "line": 0, "ink_px": [20, 2, 24, 8]})
        truth["lines"][0]["glyphs"].append(len(g) - 1)
        reading = {"pages": [{"units_frame": {"px": {"dpi": 72}}, "lines": [{"type": "text", "region": {
            "top_left_x": 0, "top_left_y": 0, "width": W, "height": 12}, "text": "\\(x f\\)i"}]}]}
        _, st = S.score_page(truth, reading)
        self.assertEqual((st["text_in_math"], st["text_in_text"]), (1, 0))

    def test_boxes_match_one_to_one(self):
        truth, reading = page()
        reading["pages"][0]["lines"].append(dict(reading["pages"][0]["lines"][1]))
        _, st = S.score_page(truth, reading)
        self.assertEqual((st["boxes_reader"], st["tp50"]), (2, 1))

    def test_the_self_test_writes_one_record_per_display(self):
        rows = [(0, "", "\\begin{multline} u \\\\ v \\end{multline}", "", "display2")]
        truth, _ = page(rows)
        self.assertEqual(sorted({g["line"] for g in truth["glyphs"]}), [0, 1])
        sc, st = S.score_page(truth, S.truth_reading(truth))
        self.assertEqual((sc["all"]["exact"], st["boxes_reader"], st["tp75"]), (1, 1, 1))


class Frame(unittest.TestCase):
    def test_region_dpi_from_each_reader_form(self):
        self.assertEqual(T.region_dpi({"units_frame": {"px": {"dpi": 400}}, "px_per_pt": 5.555556}), 400.0)
        self.assertEqual(T.region_dpi({"px_per_pt": 3.472222}), 250.0)                 # the stream route
        self.assertEqual(T.region_dpi({}), 400.0)                                      # gd3

    def test_a_stream_page_at_250_dpi_scores_as_at_72(self):
        truth, reading = page()
        pg = reading["pages"][0]
        del pg["units_frame"]
        pg["px_per_pt"] = 250 / 72.0
        for ln in pg["lines"]:
            ln["region"] = {k: v * 250 / 72.0 for k, v in ln["region"].items()}
        sc, st = S.score_page(truth, reading)
        self.assertEqual((sc["all"]["exact"], st["tp75"], st["reached"]), (1, 1, 17))


class Spelling(unittest.TestCase):
    def test_text_characters_map_to_commands(self):
        self.assertEqual([S.char_key(c) for c in "x≤α×Ω−ϕφεϵ"],
                         ["x", "\\le", "\\alpha", "\\times", "\\Omega", "-", "\\phi", "\\varphi", "\\varepsilon", "\\epsilon"])

    def test_ligature_letters_and_function_letters(self):
        self.assertEqual(S.truth_keys({"mode": "text", "label": "fi"}), ["f", "i"])
        self.assertEqual(S.line_tokens({"type": "text", "text": "a \\(\\sin x\\)"}, 0)[0],
                         [("a", None), ("s", (0, 1)), ("i", (0, 1)), ("n", (0, 1)), ("x", (0, 1))])

    def test_an_unparsed_run_falls_back_to_its_symbols(self):
        toks, spans, bad = S.line_tokens({"type": "text", "text": "\\(x^{a}^{b}\\)"}, 3)
        self.assertEqual(([t for t, _ in toks], spans, bad), (["x", "a", "b"], 1, 1))

    def test_a_tag_is_text_and_bars_are_dropped(self):
        toks, _, _ = S.line_tokens({"type": "math", "text": "\\[ \\frac{a}{b} \\tag{2} \\]"}, 0)
        self.assertEqual(toks, [("a", (0, 0)), ("b", (0, 0)), ("(", None), ("2", None), (")", None)])


class Align(unittest.TestCase):
    def test_ties_go_to_the_same_mode(self):
        self.assertEqual(S.align([("1", True)], [("1", True), ("1", False)]), {0: 0})
        self.assertEqual(S.align([("1", True)], [("1", False), ("1", True)]), {0: 1})
        self.assertEqual(S.align([("x", True)], [("x", False)]), {0: 0})                    # across modes still

    def test_the_equation_number_does_not_take_the_formulas_digit(self):
        truth, reading = page()
        reading["pages"][0]["lines"][1]["region"]["width"] += 18                            # the tag's glyphs too
        sc, st = S.score_page(truth, reading)
        self.assertEqual((sc["display"]["exact"], st["text_in_text"]), (1, 7))


class Order(unittest.TestCase):
    def test_a_limit_and_an_accent_go_in_tree_order(self):
        """TeX sets an upper limit before its operator and an accent before its base; the reader writes base first"""
        root = tree("\\sum_{i}^{n} \\hat{v}")
        rank = {}
        for i, n in enumerate(T.leaves(root, [])): n["glyphs"] = [10 + i]
        truth = {"formulas": [{"mexpr": root}]}
        rank = S.canonical_rank(truth)
        G = collections.defaultdict(lambda: {"formula": 0})
        setting = [12, 10, 11, 14, 13]                                     # n \sum i \hat v, as TeX sets them
        self.assertEqual(S._reading_order(setting, G, rank), [10, 11, 12, 13, 14])


class SelfTest(unittest.TestCase):
    def test_the_truth_against_itself_is_exact(self):
        truth, _ = page()
        sc, st = S.score_page(truth, S.truth_reading(truth))
        a = sc["all"]
        self.assertEqual((a["formulas"], a["exact"], a["in_math"], a["glyphs"]), (7, 7, 13, 13))
        self.assertEqual((st["text_in_math"], st["tp50"], st["boxes_reader"]), (0, 1, 1))


class Rows(unittest.TestCase):
    def test_set_rows_and_cli(self):
        truth, reading = page()
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            os.makedirs(os.path.join(d, "set", "p0001")); os.makedirs(os.path.join(d, "rd", "p0001"))
            with open(os.path.join(d, "set", "p0001", "truth.json"), "w") as fh: json.dump(_plain(truth), fh)
            with open(os.path.join(d, "rd", "p0001", "p0001.lines.json"), "w") as fh: json.dump(reading, fh)
            rows = S.rows(os.path.join(d, "set"), os.path.join(d, "rd"), "r1")
            st = S.rows(os.path.join(d, "set"), None, "truth", self_test=True)
        alls = {r[0]: r for r in rows if r[2] == "all"}
        self.assertEqual(len(alls["ALL"]), len(S.header()))
        self.assertEqual(alls["ALL"][3:3 + len(S.FIELDS)], [7, 1, 1, 3, 13, 11, 1, 0, 1])
        self.assertEqual([r for r in st if r[0] == "ALL" and r[2] == "all"][0][4], 7)


def _plain(truth):
    return json.loads(json.dumps(truth))


if __name__ == "__main__":
    unittest.main()
