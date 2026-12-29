"""tools/groupset.py's hermetic parts: group kinds and their sources (markers, numbering), the row marker, the
relation x, adjacency and lines_up, the split-group refusal. The set itself needs pdflatex and gs and is not built
here."""
import ast
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import groupset as G                     # noqa: E402


class Kinds(unittest.TestCase):
    def test_every_kind_fires_on_its_page_kind(self):
        seen = {}
        for kind in G.KINDS:
            for seed in range(20):
                r = random.Random(seed); r.faces = False
                tex, groups, lang = G.page_source(r, kind)
                for g in groups:
                    seen.setdefault(kind, set()).add(g["group"] + ("-lap" if g["lap"] else ""))
                if kind == "derivation":
                    self.assertTrue(any(row in tex for row in G.DE_ROWS))
                    self.assertEqual(lang, "de")
        self.assertEqual(seen["proseless"], {"single", "single-lap", "aligned", "mixed"})
        self.assertEqual(seen["catalogue"], {"list", "table"})
        self.assertEqual(seen["continued"], {"continued", "mixed", "single"})
        self.assertEqual(seen["derivation"], {"single", "single-lap", "continued"})

    def test_shapes_of_each_kind(self):
        r = random.Random(7); r.faces = False
        for _ in range(30):
            c = G.group(r, "continued")
            self.assertNotEqual(c["rows"][0]["cells"][0], "")
            self.assertTrue(all(row["cells"][0] == "" for row in c["rows"][1:]))
            self.assertTrue(all(row["cells"][1].split()[0] in G.RELS for row in c["rows"]))
            m = G.group(r, "mixed")
            self.assertTrue(any(row["cells"][1].startswith("\\quad ") for row in m["rows"]))
            self.assertTrue(any(row["cells"][1].split()[0] in G.RELS for row in m["rows"]))
            for k, n in (("list", 2), ("table", 3)):
                t = G.group(r, k)
                self.assertTrue(all(len(row["cells"]) == n for row in t["rows"]))
                self.assertFalse(any("=" in cell for row in t["rows"] for cell in row["cells"]))
                self.assertFalse(any(row["numbered"] for row in t["rows"]))
            self.assertEqual(G.group(r, "lap")["rows"][0]["cells"][1], "=")


class Source(unittest.TestCase):
    def test_every_row_carries_its_marker_and_numbering(self):
        g = {"group": "continued", "lap": False, "rows": [{"cells": ["a", "= b"], "numbered": True},
                                                          {"cells": ["", "= c"], "numbered": False}]}
        s = G.group_source(4, g)
        self.assertIn("\\special{gs:4.0}a&= b \\\\", s)
        self.assertIn("\\special{gs:4.1}&= c\\nonumber", s)
        self.assertTrue(s.startswith("\\begin{align}"))
        g["rows"][0]["numbered"] = False
        s = G.group_source(4, g)
        self.assertTrue(s.startswith("\\begin{align*}"))
        self.assertNotIn("\\nonumber", s)

    def test_lap_and_plain_singles_and_catalogue_rows(self):
        lap = {"group": "single", "lap": True, "rows": [{"cells": ["x", "=", "y"], "numbered": False}]}
        self.assertEqual(G.group_source(0, lap), "\\begin{equation*}\\special{gs:0.0}\\mathllap{x} = \\mathrlap{y}"
                                                 "\\end{equation*}")
        self.assertEqual(G.row_latex(lap, lap["rows"][0]), "x = y")
        lap["lap"] = False; lap["rows"][0]["numbered"] = True
        self.assertEqual(G.group_source(0, lap), "\\begin{equation}\\special{gs:0.0}x = y\\end{equation}")
        t = {"group": "table", "lap": False, "rows": [{"cells": ["A", "1", "2"], "numbered": False},
                                                      {"cells": ["B", "3", "4"], "numbered": False}]}
        s = G.group_source(2, t)
        self.assertIn("\\special{gs:2.0}A&1&2\\cr", s)
        self.assertIn("\\special{gs:2.1}B&3&4\\cr", s)
        self.assertEqual(s.count("&\\hfil#"), 2)
        self.assertEqual(G.row_latex(t, t["rows"][1]), "B & 3 & 4")
        c = {"group": "continued", "lap": False, "rows": [{"cells": ["", "= z"]}]}
        self.assertEqual(G.row_latex(c, c["rows"][0]), "&= z")


class Marker(unittest.TestCase):
    class N:
        def __init__(self, kind, text="", children=()):
            self.kind, self.text, self.children = kind, text, list(children)

    def test_one_marker_none_and_two_refused(self):
        N = self.N
        line = N("hbox", children=[N("char"), N("hbox", children=[N("special", "gs:3.2")]), N("special", "fs:d1")])
        self.assertEqual(G.marker(line), (3, 2))
        self.assertIsNone(G.marker(N("hbox", children=[N("char"), N("special", "other")])))
        self.assertIsNone(G.marker(N("hbox", children=[N("special", "fs:7.1"), N("special", "pdf:1.2")])))
        two = N("hbox", children=[N("special", "gs:1.0"), N("special", "gs:1.1")])
        with self.assertRaises(ValueError): G.marker(two)


def glyph(name, x0, x1, role=None):
    return {"name": name, "ink_px": [x0, 0, x1, 10], "role": role}


class Relations(unittest.TestCase):
    def test_first_relation_glyph_not_a_number(self):
        gl = [glyph("A", 0, 5), glyph("equal", 10, 20, "number"), glyph("lessequal", 30, 34), glyph("equal", 50, 60)]
        self.assertEqual(G._relation_x(gl, [0, 1, 2, 3]), 32.0)
        self.assertIsNone(G._relation_x(gl, [0, 1]))

    def test_adjacency_and_lines_up_on_both_sides_of_the_limit(self):
        def f(mk, lines, rel): return {"marker": mk, "lines": lines, "relation_px": rel}
        lines = [{"formula": 0}, {"formula": 1}, {"formula": None}, {"formula": 3}, {"formula": 4}, {"formula": 5}]
        e = G.LINE_UP_PX
        fs = [f(0, [0], 100.0), f(1, [1], 100.0 + e), f(3, [3], 100.0), f(4, [4], 100.0 + e + 0.01), f(5, [5], None)]
        G.adjacent(fs, lines)
        self.assertEqual([x["after"] for x in fs], [None, 0, None, 3, 4])
        self.assertEqual([x["lines_up"] for x in fs], [None, True, None, False, None])
        self.assertAlmostEqual(fs[1]["relation_dx_px"], e)


class Rows(unittest.TestCase):
    def test_a_group_split_across_pages_is_refused_and_a_whole_one_kept(self):
        g = {"group": "continued", "lap": False, "rows": [{"cells": ["a", "= b"], "numbered": False},
                                                          {"cells": ["", "= c"], "numbered": False}]}
        gl = [glyph("a", 0, 5), glyph("equal", 10, 20), glyph("b", 25, 30)]
        for x in gl: x.update(formula=0, label=x["name"])
        whole = [{"formula": 0, "row": 0, "glyphs": [0, 1]}, {"formula": 0, "row": 1, "glyphs": [2]}]
        (k, _, rows), = G._rows([g], gl, whole)
        self.assertEqual([r["line"] for r in rows], [0, 1])
        self.assertEqual(rows[0]["relation_px"], 15.0)
        self.assertEqual(rows[1]["latex"], "&= c")
        with self.assertRaises(ValueError): G._rows([g], gl, whole[:1])
        self.assertEqual(G._rows([g], gl, []), [])


class Syntax(unittest.TestCase):
    def test_python_37(self):
        path = os.path.join(os.path.dirname(__file__), "..", "tools", "groupset.py")
        with open(path, encoding="utf-8") as fh:
            ast.parse(fh.read(), feature_version=(3, 7))


if __name__ == "__main__":
    unittest.main()
