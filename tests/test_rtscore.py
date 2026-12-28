"""rtscore: G1 edges by kind over canonical leaves; G2 a line's rows by owned ink; G3 alignment with G errors in
place; G4 right / wrong kind / missing / unaligned / cross row / extra; G5 unparsed and not reached stay in the
denominator; G6 the truth against itself is all right; G7 the reader's spellings. One hand-built page (72 dpi) whose
trees come from synth's own builder, so every field fires where it was placed."""
import collections
import json
import os
import tempfile
import unittest
from unittest import mock

from inkdrill import latexmath as L
from inkdrill import rtscore as T
from inkdrill import synth as S
from inkdrill.texmath import Unsupported

W, H = 140, 50
ROW0 = "x^{2}+\\frac{a}{b} m n g + h"
ROW1 = "= y_{1}"
F1 = "p^{q}"
F2 = "r_{s}"


def tree(src):
    return S._list(L.parse(L.tokens(src)), S.Reg(), 0, True)


def page():
    """formula 0, a display of two printed rows (rows 0 and 1, a GRID as synth's multline); formula 1 one row (2).
    Each leaf owns a 4x6 block, left to right in its row; the fraction's bar is rule 0. The reader reads row 0 as
    "x_{2}+\\frac{a}{c} m k n g h": x->2 a sub for the truth's sup (wrong kind), c for b (a G error in place: the
    den edge stays right), k inserted between m and n (m->n missing), the second + dropped (g->+ and +->h
    unaligned) so g->h is an extra edge; row 1 is read by no line (not reached), the grid's row edge is cross row;
    formula 1 is read as p^{q}^{r}, which does not parse (missing, unparsed)"""
    g = S._node("GRID")
    for src in (ROW0, ROW1):
        S._kid(g, "cell", tree(src)); S._kid(g, "rowend", S._node("ROW"))
    f1, f2 = tree(F1), tree(F2)
    glyphs, rules, own = [], [], bytearray(2 * W * H)
    boxes = collections.defaultdict(list)                     # row -> leaf boxes, in canonical order

    def block(row, v):
        x0 = 2 + 6 * len(boxes[row]); y0 = 2 + 12 * row
        for j in range(y0, y0 + 6):
            for i in range(x0, x0 + 4): own[2 * (j * W + i)] = v >> 8; own[2 * (j * W + i) + 1] = v & 255
        boxes[row].append((x0, y0, x0 + 4, y0 + 6))
        return [x0, y0, x0 + 4, y0 + 6]

    for f, (root, rows) in enumerate(((g, (0, 1)), (f1, (2,)), (f2, (3,)))):
        for n in T.leaves(root, []):
            row = rows[0] if len(rows) == 1 else (0 if _in(n, g["kids"][0]["node"]) else 1)
            if n["kind"] == "FRAC":
                n["rule"] = len(rules)
                rules.append({"line": row, "formula": f, "box_px": None, "_row": row})
            else:
                n["glyphs"] = [len(glyphs)]
                glyphs.append({"tex": n["label"], "label": n["label"], "mode": "math", "line": row, "formula": f})
    G = len(glyphs)
    for f, root in enumerate((g, f1, f2)):                     # ink in canonical order, row by row
        for n in T.leaves(root, []):
            if n["kind"] == "FRAC": r = rules[n["rule"]]; r["box_px"] = block(r["_row"], G + 1 + n["rule"])
            else: k = n["glyphs"][0]; glyphs[k]["ink_px"] = block(glyphs[k]["line"], k + 1); glyphs[k]["ink_px_count"] = 24
    formulas = [{"kind": "display", "mexpr": g, "latex": "\\begin{multline}%s \\\\ %s\\end{multline}" % (ROW0, ROW1),
                 "glyphs": [k for k in range(G) if glyphs[k]["formula"] == 0]},
                {"kind": "display", "mexpr": f1, "latex": F1, "glyphs": [k for k in range(G) if glyphs[k]["formula"] == 1]},
                {"kind": "inline", "mexpr": f2, "latex": F2, "glyphs": [k for k in range(G) if glyphs[k]["formula"] == 2]}]
    for fm in formulas:
        bs = [glyphs[k]["ink_px"] for k in fm["glyphs"]]
        fm["box_px"] = [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)]
    truth = {"page": {"dpi": 72}, "glyphs": glyphs, "rules": rules, "formulas": formulas}
    unit = lambda b: {"box_pt": list(b), "cand": [["?", 1.0]]}
    region = {"top_left_x": 0, "top_left_y": 0, "width": W, "height": 10}
    reading = {"pages": [{"units_frame": {"px": {"dpi": 72}}, "lines": [
        {"type": "math", "region": region, "units": [unit(b) for b in boxes[0]],
         "text": "\\[ x_{2}+\\frac{a}{c} m k n g h \\tag{3} \\]"},
        {"type": "math", "region": region, "units": [unit(b) for b in boxes[2]], "text": "\\[ p^{q}^{r} \\]"},
        {"type": "text", "region": region, "text": "so \\(q\\) and \\( r^{s} \\) end",      # run 1 has no symbols
         "symbols": [{"c": "?", "p": 1.0, "run": 2, "bbox": list(b)} for b in boxes[3]]}]}]}
    return truth, (W, H, bytes(own)), reading


def _in(n, root):
    return any(x is n for x in T.leaves(root, []))


class Fields(unittest.TestCase):
    def setUp(self):
        self.truth, self.owner, self.reading = page()
        self.conf = collections.Counter()
        self.sc, self.st = T.score_page(self.truth, self.owner, self.reading, self.conf)

    def test_every_field_fires_where_it_was_built(self):
        a = self.sc["all"]
        self.assertEqual({f: a[f] for f in T.FIELDS},
                         {"truth": 14, "right_kind": 6, "wrong_kind": 1, "missing": 1, "missing_unparsed": 1, "unaligned": 2,
                          "not_reached": 2, "cross_row": 1, "extra": 1})
        self.assertEqual(self.sc["sup"]["wrong_kind"], 1)
        self.assertEqual(self.sc["frac_den"]["right_kind"], 1)                  # b read c: G's, not R's
        self.assertEqual(self.sc["right"]["missing"], 1)
        self.assertEqual(self.sc["sup"]["missing_unparsed"], 1)
        self.assertEqual(self.sc["sub"]["not_reached"], 1)
        self.assertEqual(self.sc["row_below"]["cross_row"], 1)
        self.assertEqual(self.sc["right"]["extra"], 1)
        self.assertEqual(self.conf, {("sup", "sub"): 1})
        where = []
        T.score_page(self.truth, self.owner, self.reading, where=where)
        self.assertEqual([x[:2] + x[3:] for x in where], [(0, 0, "sup", "sub")])
        self.assertIn("x_{2}", where[0][2])

    def test_the_counts_add_up(self):
        for k, c in self.sc.items():
            self.assertEqual(c["truth"], sum(c[f] for f in T.FIELDS[1:-1]), k)
        self.assertEqual(sum(self.sc[k]["truth"] for k in T.KINDS), self.sc["all"]["truth"])

    def test_the_stats(self):
        self.assertEqual({k: self.st[k] for k in T.STATS},
                         {"lines": 2, "scored": 2, "unparsed": 1, "no_maths": 0, "leaves": 13, "aligned": 10, "same": 9,
                          "inked": 11, "inked_aligned": 10})                    # the dropped + is inked, unaligned

    def test_unparsed_keeps_the_denominator(self):
        bad = json.loads(json.dumps(self.reading))
        bad["pages"][0]["lines"][0]["text"] = "\\[ x^{a}^{b} \\]"
        sc, st = T.score_page(self.truth, self.owner, bad)
        self.assertEqual(sc["all"]["truth"], 14)
        self.assertEqual(sc["all"]["missing_unparsed"], 11)
        self.assertEqual(st["unparsed"], 2)

    def test_a_row_two_lines_read_is_scored_once_by_the_better(self):
        two = json.loads(json.dumps(self.reading))
        half = dict(two["pages"][0]["lines"][0]); half["units"] = half["units"][:3]; half["text"] = "\\[ x^{2} \\]"
        two["pages"][0]["lines"].append(half)
        sc, st = T.score_page(self.truth, self.owner, two)
        self.assertEqual(dict(sc["all"]), dict(self.sc["all"]))
        self.assertEqual((st["lines"], st["scored"]), (3, 2))

    def split(self, second):
        """row 0 read as two lines: x_{2}+\\frac{a}{c} over its first six leaves' ink, then `second` over the rest"""
        two = json.loads(json.dumps(self.reading))
        a = two["pages"][0]["lines"][0]; b = dict(a)
        a["units"], b["units"] = a["units"][:6], a["units"][6:]
        a["text"], b["text"] = "\\[ x_{2}+\\frac{a}{c} \\]", second
        two["pages"][0]["lines"].insert(1, b)
        return T.score_page(self.truth, self.owner, two)

    def test_fragments_of_one_formula_are_scored_together(self):
        sc, st = self.split("\\[ m k n g h \\]")
        a = sc["all"]
        self.assertEqual((a["truth"], a["right_kind"], a["missing"], a["wrong_kind"], a["unaligned"], a["extra"]),
                         (14, 5, 2, 1, 2, 1))                                   # bar -> m spans the split: missing
        self.assertEqual(st["scored"], 3)

    def test_an_unparsed_fragment_takes_only_the_edges_at_its_ink(self):
        sc, st = self.split("\\[ m k n g^{a}^{b} h \\]")
        a = sc["all"]
        self.assertEqual((a["right_kind"], a["wrong_kind"], a["missing_unparsed"]), (4, 1, 6))   # 5 at its ink + f1's
        self.assertEqual(st["unparsed"], 2)

    def test_a_glyph_owning_no_pixel_goes_with_its_neighbour(self):
        """G3: the numerator a owns no pixel (covered, as an accent by its base can be); it still aligns, so its
        edge is scored rather than unaligned"""
        w, h, own = self.owner
        a = next(k for k, g in enumerate(self.truth["glyphs"]) if g["tex"] == "a") + 1
        cleared = bytearray(own)
        for i in range(0, len(cleared), 2):
            if (cleared[i] << 8 | cleared[i + 1]) == a: cleared[i] = cleared[i + 1] = 0
        sc, st = T.score_page(self.truth, (w, h, bytes(cleared)), self.reading)
        self.assertEqual((sc["frac_num"]["right_kind"], sc["all"]["unaligned"]), (1, 2))
        self.assertEqual((st["inked"], st["inked_aligned"]), (10, 9))

    def test_an_unowned_glyph_in_the_second_fragment_stays_there(self):
        """G3: n owns no pixel and lies in the second fragment's run of leaves; it goes with its neighbour m there,
        not with the first fragment, so n -> g is scored right as before"""
        w, h, own = self.owner
        v = next(k for k, g in enumerate(self.truth["glyphs"]) if g["tex"] == "n") + 1
        cleared = bytearray(own)
        for i in range(0, len(cleared), 2):
            if (cleared[i] << 8 | cleared[i + 1]) == v: cleared[i] = cleared[i + 1] = 0
        base, _ = self.split("\\[ m k n g h \\]")
        self.owner = (w, h, bytes(cleared))
        sc, _ = self.split("\\[ m k n g h \\]")
        self.assertEqual(dict(sc["all"]), dict(base["all"]))

    def test_no_reading_is_all_not_reached(self):
        sc, st = T.score_page(self.truth, self.owner, None)
        self.assertEqual((sc["all"]["truth"], sc["all"]["not_reached"], sc["all"]["cross_row"]), (14, 13, 1))


class Inline(unittest.TestCase):
    """G9: a text line's k-th run against the inline formulas, apart from the displays"""
    def test_the_run_is_scored_and_displays_are_not(self):
        truth, owner, reading = page()
        conf, where = collections.Counter(), []
        sc, st = T.score_page(truth, owner, reading, conf, where, scope="inline")
        self.assertEqual((sc["all"]["truth"], sc["sub"]["wrong_kind"]), (1, 1))
        self.assertEqual(conf, {("sub", "sup"): 1})
        self.assertEqual(where[0][2].strip(), "r^{s}")                                 # run 2's source, not run 1's
        self.assertEqual((st["lines"], st["scored"]), (1, 1))
        al, _ = T.score_page(truth, owner, reading, scope="all")
        self.assertEqual(al["all"]["truth"], 15)                                        # 14 display + 1 inline
        self.assertEqual(T.score_page(truth, owner, T.truth_reading(truth), scope="all")[0]["all"]["right_kind"], 14)


class SelfTest(unittest.TestCase):
    def test_the_truth_against_itself_is_all_right(self):
        truth, owner, _ = page()
        sc, st = T.score_page(truth, owner, T.truth_reading(truth))
        a = sc["all"]
        self.assertEqual((a["truth"], a["right_kind"], a["cross_row"], a["extra"]), (14, 13, 1, 0))
        self.assertEqual((st["leaves"], st["aligned"], st["same"], st["inked"]), (16, 16, 16, 16))   # the bar too

    def test_a_record_with_no_units_is_its_region(self):
        """G9: pdfreader's stream route writes math records with a region and no units"""
        truth, owner, _ = page()
        rd = T.truth_reading(truth)
        for ln in rd["pages"][0]["lines"]: ln.pop("units", None)
        sc, st = T.score_page(truth, owner, rd)
        self.assertEqual((sc["all"]["truth"], sc["all"]["right_kind"], st["scored"]), (14, 13, 2))
        for ln in rd["pages"][0]["lines"]: ln.pop("region", None)        # text lines have none
        self.assertEqual(T.score_page(truth, owner, rd)[1]["lines"], 0)                  # neither: no item

    def test_a_small_row_is_kept_by_its_own_ink(self):
        """G2: row 1 holds 3 of formula 0's 14 leaves; with the share floor raised past it, the half-of-the-row
        rule alone keeps it"""
        truth, owner, _ = page()
        with mock.patch.object(T, "ROW_SHARE", 0.5):
            sc, st = T.score_page(truth, owner, T.truth_reading(truth))
        self.assertEqual((sc["all"]["right_kind"], sc["all"]["not_reached"]), (13, 0))


class Edges(unittest.TestCase):
    def kinds(self, src):
        t = T.reader_tree(src)
        ls = T.leaves(t, [])
        return sorted((T.key(ls[[id(x) for x in ls].index(id(a))]), T.key(b), k) for a, b, k in T.edges(t, []))

    def test_kinds(self):
        self.assertEqual(self.kinds("x^{2}_{i}"), [("x", "2", "sup"), ("x", "i", "sub")])
        self.assertEqual(self.kinds("\\frac{a}{b}"), [("-", "a", "frac_num"), ("-", "b", "frac_den")])
        self.assertEqual(self.kinds("\\hat{v}"), [("v", "\\hat", "accent")])
        self.assertEqual(self.kinds("\\overline{v}"), [("v", "-", "accent")])           # G7: \bar's key

    def test_braces_and_tails_do_not_matter(self):
        self.assertEqual(self.kinds("a {b c} d"), self.kinds("a b c d"))
        self.assertEqual(self.kinds("a, \\quad b \\, c \\qquad d \\; e"), self.kinds("a, b c d e"))   # spacing
        self.assertIn(("a", "?", "right"), self.kinds("a \\quadx"))                 # a longer name is no \\quad
        self.assertIn(("c", "=", "right"), self.kinds("a + c & = d"))                   # the cell's tail

    def test_environments_cases_and_rows(self):
        k = self.kinds("f = \\begin{cases} a & b \\\\ c & d \\end{cases}")
        self.assertIn(("=", "\\{", "right"), k)
        self.assertIn(("a", "c", "row_below"), k)
        self.assertIn(("a", "b", "right"), k)
        k = self.kinds("G = \\begin{pmatrix} a & b \\\\ c & d \\end{pmatrix}")              # the parens as built
        self.assertIn(("=", "(", "right"), k)
        self.assertIn(("(", "a", "right"), k)
        self.assertIn(("a", ")", "right"), k)                                        # from the GRID's head, as synth
        self.assertIn(("=", "[", "right"), self.kinds("G = \\begin{bmatrix} a \\end{bmatrix}"))
        self.assertNotIn(("=", "(", "right"), self.kinds("G = \\begin{matrix} a \\end{matrix}"))
        self.assertEqual(self.kinds("\\begin{aligned} a &= b \\\\ c &= d \\end{aligned} \\tag{2}"),
                         self.kinds("\\begin{array}{ll} a &= b \\\\ c &= d \\end{array}"))

    def test_the_readers_spellings(self):
        self.assertEqual([T.key(n) for n in T.leaves(T.reader_tree("\\bigl( x \\div \\mathbb{R} \\bigr) ä"), [])],
                         ["(", "x", "?", "R", ")", "?"])
        for bad in ("\\underline{x}", "\\begin{a} \\begin{b} x \\end{b} \\end{a}", "\\begin{aligned} x", "x^{a}^{b}"):
            with self.assertRaises(Unsupported, msg=bad): T.reader_tree(bad)
        self.assertIsNotNone(T.reader_tree("\\[ x \\]"))                               # both sides of a refusal
        self.assertEqual(self.kinds("\\stackrel{a}{=}"), [("=", "a", "sup")])
        for frac in ("\\tfrac", "\\dfrac"):                                           # a style: the same edges
            self.assertEqual(self.kinds(frac + "{a}{b}"), self.kinds("\\frac{a}{b}"))
        self.assertEqual(self.kinds("\\underset{i}{\\sum}"), [("\\sum", "i", "sub")])
        self.assertEqual(self.kinds("\\sqrt{x}"), [("?", "x", "right")])                  # a radical: a ? leaf
        self.assertEqual(self.kinds("\\widetilde{x}"), [("x", "\\tilde", "accent")])

    def test_align_keeps_substitutions(self):
        self.assertEqual(T.align(list("abc"), list("axc")), {0: 0, 1: 1, 2: 2})
        self.assertEqual(T.align(list("abc"), list("ac")), {0: 0, 2: 1})


class Rows(unittest.TestCase):
    def test_set_rows_and_the_self_test_cli(self):
        truth, owner, reading = page()
        w, h, own = owner
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            os.makedirs(os.path.join(d, "set", "p0001")); os.makedirs(os.path.join(d, "rd", "p0001"))
            with open(os.path.join(d, "set", "p0001", "truth.json"), "w") as fh: json.dump(_plain(truth), fh)
            with open(os.path.join(d, "set", "p0001", "owner.pgm"), "wb") as fh:
                fh.write(b"P5\n%d %d\n65535\n" % (w, h) + own)
            with open(os.path.join(d, "rd", "p0001", "p0001.lines.json"), "w") as fh: json.dump(reading, fh)
            rows = T.rows(os.path.join(d, "set"), os.path.join(d, "rd"), "r1")
            st = T.rows(os.path.join(d, "set"), None, "truth", self_test=True)
            out = os.path.join(d, "disp.tsv")
            with mock.patch("sys.stdout"): T.main([os.path.join(d, "set"), os.path.join(d, "rd"), "--displays", out])
            with open(out) as fh: disp = fh.read().splitlines()
        self.assertEqual(disp[1].split("\t")[:6], ["p0001", "0", "0", "sup", "sub", "1"])
        alls = {r[0]: r for r in rows if r[2] == "all"}
        self.assertEqual(alls["ALL"][3:3 + len(T.FIELDS)], [14, 6, 1, 1, 1, 2, 2, 1, 1])
        self.assertEqual(len(alls["ALL"]), len(T.header()))
        at = lambda c: alls["ALL"][T.header().index(c)]
        self.assertEqual((at("reached"), at("right_of_reached"), at("right_of_truth")), (11, "54.5", "42.9"))   # 6/11, 6/14
        self.assertEqual(T.rates(collections.Counter()), [0, "", ""])
        sall = [r for r in st if r[0] == "ALL" and r[2] == "all"][0]
        self.assertEqual(sall[3:5], [14, 13])


def _plain(truth):
    """the truth as synth writes it: no private keys"""
    for r in truth["rules"]: r.pop("_row", None)
    return truth


if __name__ == "__main__":
    unittest.main()
