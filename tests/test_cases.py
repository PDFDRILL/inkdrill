"""texmath.var_delimiter and synth's cases box against TeX's own \\showbox (tests/fixtures/cases-showbox.txt,
recorded by tools/cases_fixture.py from hand-written sources): every delimiter box node for node, every char of a
cases display at TeX's position to the sp, and the truth a cases display leaves (brace SYM, GRID, relations)."""
from __future__ import annotations

import os
import random
import shutil
import unittest

from inkdrill import kpse
from inkdrill import latexmath as L
from inkdrill import synth as S
from inkdrill import texmath as X
from tests import _showbox as B

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "cases-showbox.txt")
#: family -> (fixture, text font): CM with EC text, and \\usepackage{mathptmx} with Times text
FIXTURES = {"cm": (FIXTURE, "ecrm1000"),
            "mathptmx": (os.path.join(os.path.dirname(__file__), "fixtures", "cases-mathptmx.txt"), "ptmr8t")}
HAVE_TFM = bool(shutil.which("kpsewhich")) and len(kpse.which("cmmi10.tfm", "cmex7.tfm").split()) == 2


def blocks(family="cm"):
    out = []
    with open(FIXTURES[family][0], encoding="utf-8") as fh: text = fh.read()
    for blk in text.split("%% ")[1:]:
        head, _, log = blk.partition("\n")
        out.append((head, B.boxes(log)[0]))
    return out


def tree(b):
    if isinstance(b, X.Char): return ("char", b.tag, b.c)
    return ("box", b.kind, b.h, b.d, b.w, b.shift, [tree(x) for x in b.list])


def tex_tree(n):
    if n[0] == "char": return ("char", n[1][0], n[1][1])
    return ("box",) + tuple(n[1]) + ([tex_tree(x) for x in n[2]],)


def _tfms(family):
    """tag -> TFM, from the family's own font table (a tag's digits are not its size: zptmcm7m7 is 7.4 pt)"""
    return {tag: f for fam in L.fonts(family).f for tag, f in fam}


WIDTH = {}


def _width(tag, code):
    return WIDTH[tag].info[code][0]


def _natural(k, d):
    if k == "char": return _width(*d)
    return {"box": lambda: d[3], "kern": lambda: d, "glue": lambda: d[0], "rule": lambda: d[2] or 0}.get(k, lambda: 0)()


def tex_chars(kids, x, y, out, w=None):
    """TeX's chars at absolute (x, baseline y). An hbox wider than its natural width stretches its fil glue (rebox's
    centring): ratio = excess / total fil, each glue rounded on the running total as §625 does"""
    fil = [float(d[1]) for k, d, _ in kids if k == "glue" and d[2] == "fil"]
    ratio = (w - sum(_natural(k, d) for k, d, _ in kids)) / sum(fil) if w is not None and fil else 0.0
    acc, done = 0.0, 0
    for k, d, sub in kids:
        if k == "glue" and d[2] == "fil" and ratio:
            acc += float(d[1]); new = int(round(ratio * acc)); x += d[0] + new - done; done = new; continue
        if k == "char": out.append((d[0], d[1], x, y)); x += _width(*d)
        elif k == "box":
            if d[0] == "h": tex_chars(sub, x, y + d[4], out, d[3])
            else: tex_vchars(sub, x, y + d[4] - d[1], out)
            x += d[3]
        elif k in ("kern",): x += d
        elif k == "glue": x += d[0]
        elif k == "rule": x += d[2] or 0
    return out


def tex_vchars(kids, x, top, out):
    for k, d, sub in kids:
        if k == "box":
            if d[0] == "h": top += d[1]; tex_chars(sub, x + d[4], top, out, d[3]); top += d[2]
            else: tex_vchars(sub, x + d[4], top, out); top += d[1] + d[2]
        elif k == "kern": top += d
        elif k == "glue": top += d[0]
        elif k == "rule": top += d[0] + d[1]


@unittest.skipUnless(HAVE_TFM, "needs the CM maths TFMs (kpsewhich cmmi10.tfm cmex7.tfm)")
class G1_DelimitersEqualTeX(unittest.TestCase):
    def test_every_size_node_for_node(self):
        for fam in FIXTURES:
            with self.subTest(fam): self._sizes(fam)

    def _sizes(self, fam):
        st, n = X.Setter(L.fonts(fam)), 0
        for head, (w, h, d, nodes) in blocks(fam):
            if not head.startswith("L "): continue
            _, style, ph, pd = head.split()
            style = X.T if style == "T" else X.S
            want = tex_tree([x for x in nodes if x[0] == "box"][0][2][0])
            got = st.var_delimiter(S.BRACE, style, st.left_right(int(ph) * 65536, int(pd) * 65536, style))
            self.assertEqual(tree(got), want, head); n += 1
        self.assertEqual(n, 16)

    def test_each_branch_fires(self):
        """a plain char, a successor, the extensible recipe with its repeaters, and script size are all in the fixture"""
        kinds = set()
        for head, (w, h, d, nodes) in blocks():
            if head.startswith("L "):
                b = [x for x in nodes if x[0] == "box"][0][2][0]
                kinds.add((head.split()[1], b[1][0], len(b[2]) > 3))
        self.assertTrue({("T", "h", False), ("T", "v", True), ("S", "h", False), ("S", "v", True)} <= kinds, kinds)

    def test_a_script_delimiter_can_come_from_the_text_size_font(self):
        st = X.Setter(L.fonts())
        b = st.var_delimiter(S.BRACE, X.S, st.left_right(6 * 65536, 65536, X.S))
        self.assertEqual(b.list[0].tag, "cmsy10")

    def test_null_delimiter_is_empty_and_sized(self):
        st = X.Setter(L.fonts())
        b = st.var_delimiter(S.NULL_DELIM, X.D, 10 ** 7)
        self.assertEqual((b.w, b.list), (L.fonts().null_delim, []))


@unittest.skipUnless(HAVE_TFM, "needs the CM maths TFMs (kpsewhich cmmi10.tfm cmex7.tfm)")
class G2_CasesEqualTeX(unittest.TestCase):
    def test_every_char_at_texs_position(self):
        for fam in FIXTURES:
            with self.subTest(fam): self._cases(fam)

    def _cases(self, fam):
        n = 0
        WIDTH.clear(); WIDTH.update(_tfms(fam))
        for head, (w, h, d, nodes) in blocks(fam):
            if not head.startswith("C "): continue
            parts = head[2:].split(" || ")
            rows = [tuple(p.split(" & ")) for p in parts[1:]]
            fm = {"kind": "display", "latex": head, "number": None, "reason": None, "mexpr": None}
            fb = S._cases_formula(S.Page(FIXTURES[fam][1], fam), fm, parts[0], rows)
            self.assertEqual((fb.w, fb.h, fb.d), (w, h, d), head)
            out = []
            S.hlist_out(fb, 0, 0, out)
            got = [(o[1].tag, o[1].c, o[2], o[3]) for o in out if o[0] == "char"]
            self.assertEqual(got, tex_chars(nodes, 0, 0, []), head); n += 1
        self.assertEqual(n, 4)


@unittest.skipUnless(HAVE_TFM, "needs the CM maths TFMs (kpsewhich cmmi10.tfm cmex7.tfm)")
class G3_CasesTruth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = S.build(7, 150, S.Outlines(150), "ibm1", 1, "blocks")[0]

    def cases(self):
        return [f for f in self.t["formulas"] if "\\begin{cases}" in f["latex"]]

    def test_brace_is_a_sym_and_the_rows_a_grid(self):
        cs = self.cases()
        self.assertTrue(cs)
        for f in cs:
            kids = [k["node"] for k in f["mexpr"]["kids"]]
            self.assertEqual([k["kind"] for k in kids[-2:]], ["SYM", "GRID"])
            br = kids[-2]
            self.assertEqual((br["label"], br["style"]), ("\\{", "\\left"))
            self.assertTrue(br["glyphs"] and all(self.t["glyphs"][g]["formula"] is not None for g in br["glyphs"]))
            rel = {(r.get("from"), r.get("to"), r["rel"]) for r in f["relations"]}
            eq = kids[-3]["glyphs"][0]
            self.assertIn((eq, br["glyphs"][0], "right"), rel)
            self.assertTrue(any(a == br["glyphs"][0] and k == "right" for a, b, k in rel if b != eq))

    def test_every_display_kind_fires_in_blocks(self):
        kinds = set()
        for seed in range(7, 10):
            t = S.build(seed, 100, S.Outlines(100), "ibm1", 1, "blocks")[0]
            for f in t["formulas"]:
                if f["kind"] == "display":
                    kinds.add(f["latex"].split("}")[0] if f["latex"].startswith("\\begin") else
                              "cases" if "cases" in f["latex"] else "single")
        self.assertEqual(kinds, {"\\begin{aligned", "\\begin{multline", "cases", "single"})

    def test_prose_mix_draws_no_cases(self):
        r = random.Random(3)
        for _ in range(2000):
            self.assertLess(r.random(), S.MIXES["prose"][2][2])
