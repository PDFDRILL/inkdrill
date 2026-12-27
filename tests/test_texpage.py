"""texpage against the boxes TeX ships for hand-written lines in the scan judge's own group document
(tests/fixtures/texpage-shipped.txt, recorded by tools/texpage_fixture.py through judge.compile_lines)."""
from __future__ import annotations

import os
import re
import unittest

from inkdrill import texmath as X
from inkdrill import texpage as P
from tests import _showbox as B
from tests.test_texmath import HAVE_TFM, tree

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "texpage-shipped.txt")
NAME = {"ecrm1000": "ecrm10"}
KEPT = ("\\pdfcolorstack", "\\special")


def _code(ch: str) -> int:
    ch = re.sub(r" \(ligature .*\)$", "", ch)
    if ch.startswith("^^") and len(ch) == 4: return int(ch[2:], 16)
    if ch.startswith("^^"): return ord(ch[2]) + (64 if ord(ch[2]) < 64 else -64)
    return ord(ch)


def tex_tree(nodes):
    """TeX's shipped box with what moves nothing removed: penalties, \\mathon/\\mathoff, zero-width glue"""
    out = []
    for n in nodes:
        if n[0] == "?" and n[1].startswith("\\inkf@"):
            name, _, ch = n[1][6:].partition(" ")
            out.append(("char", (NAME.get(name, name), _code(ch))))
        elif n[0] == "?":
            if n[1].startswith(KEPT): out.append(("w", n[1]))
        elif n[0] == "glue":
            if n[1][0]: out.append(("glue", n[1][0]))
        elif n[0] == "box": out.append(("box", n[1], tex_tree(n[2])))
        else: out.append((n[0], n[1]))
    return out


def my_tree(nodes):
    out = []
    for n in nodes:
        if isinstance(n, X.Whatsit):
            if n.text.startswith(KEPT): out.append(("w", n.text))
        elif isinstance(n, X.Box): out.append(("box", (n.kind, n.h, n.d, n.w, n.shift), my_tree(n.list)))
        elif isinstance(n, X.Glue):
            if n.w: out.append(("glue", n.w))
        else: out += tree([n])
    return out


def cases():
    out = []
    for blk in open(FIXTURE, encoding="utf-8").read().split("%% ")[1:]:
        src, _, log = blk.partition("\n")
        rows = log.rstrip("\n").split("\n")
        m = re.match(r"\\vbox\(([-\d.]+)\+([-\d.]+)\)x([-\d.]+)", rows[0])
        kids, _ = B.parse(rows[1:], 0, 1)
        out.append((src, [("box", ("v", B.sp(m.group(1)), B.sp(m.group(2)), B.sp(m.group(3)), 0), tex_tree(kids))]))
    return out


@unittest.skipUnless(HAVE_TFM, "needs the CM and EC TFMs")
class G1_PagesEqualTeX(unittest.TestCase):
    def test_every_page_equals_the_shipped_box(self):
        bad = []
        for src, want in cases():
            got = my_tree([P.page(src)])
            if got != want: bad.append("%s\n   ours %s\n   TeX  %s" % (src, str(got)[:600], str(want)[:600]))
        self.assertEqual(bad, [], "\n".join(bad[:3]))

    def test_the_fixture_has_a_page_wider_than_the_hsize_and_one_with_maths(self):
        widths = [want[0][1][3] for src, want in cases()]
        self.assertTrue(any(w > P.HSIZE for w in widths) and any(w == P.HSIZE for w in widths))
        self.assertTrue(any("\\(" in src for src, want in cases()))


class G2_Arithmetic(unittest.TestCase):
    def test_print_scaled_reads_back(self):
        for s in (0, 1, 65535, 65536, 163840, 13627420, 22922964, -163840, 7):
            text = P.print_scaled(s)
            self.assertEqual(B.sp(text), s, text)
        self.assertEqual([P.print_scaled(v) for v in (163840, 65536, 1, -32768)], ["2.5", "1.0", "0.00002", "-0.5"])


if __name__ == "__main__":
    unittest.main()
