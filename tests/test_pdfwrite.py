"""pdfwrite: the clean-room PDF writer. Its listing reader item by item, its refusals both ways, and its pages
against pdfTeX's: the 15 pages of tests/fixtures/texpage-shipped.pdf (recorded by tools/texpage_fixture.py through
judge.compile_lines), from TeX's own listing and from texpage's."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import unittest
import zlib

from inkdrill import pdfwrite as W
from inkdrill import texpage as P
from tests.test_texmath import HAVE_TFM
from tests.test_texpage import blocks as fixture_blocks

FIX = os.path.join(os.path.dirname(__file__), "fixtures")
HAVE_TREE = HAVE_TFM and bool(shutil.which("kpsewhich"))


class G1_ReadsEveryItem(unittest.TestCase):
    def test_boxes_rules_glue_kerns(self):
        b = W.parse_item("\\hbox(9.83821+2.56187)x89.19337, glue set - 0.5fil, shifted -3.91582")
        self.assertEqual((b.kind, b.h, b.d, b.w, b.glue_sign, b.glue_set, b.glue_order, b.shift),
                         ("hbox", 644757, 167895, 5845377, -1, 0.5, 1, -256627))
        b = W.parse_item("\\vbox(0.0+0.0)x345.0")
        self.assertEqual((b.kind, b.glue_sign, b.shift), ("vbox", 0, 0))
        b = W.parse_item("\\hbox(6.76+2.165)x345.0, glue set 0.36328")              # a justified line: no order
        self.assertEqual((b.glue_sign, b.glue_set, b.glue_order), (1, 0.36328, 0))
        b = W.parse_item("\\hbox(6.76+2.165)x345.0, glue set - 0.5, shifted 1.5")
        self.assertEqual((b.glue_sign, b.glue_set, b.glue_order, b.shift), (-1, 0.5, 0, 98304))
        self.assertEqual(W.parse_item("\\vbox(600.0+0.0)x345.0, glue set 2.1").glue_sign, 1)
        r = W.parse_item("\\rule(*+*)x0.4")
        self.assertEqual((r.kind, r.running, r.w), ("rule", (True, True, False), 26214))
        g = W.parse_item("\\glue(\\parfillskip) 0.0 plus 1.0fil minus 2.0")
        self.assertEqual((g.kind, g.text, g.w, g.stretch, g.stretch_order, g.shrink, g.shrink_order),
                         ("glue", "parfillskip", 0, 65536, 1, 131072, 0))
        self.assertEqual(W.parse_item("\\glue 0.0 plus 0.0001fill").stretch_order, 2)
        self.assertEqual([(k.text, k.w) for k in map(W.parse_item, ("\\kern-0.27771", "\\kern 2.0", "\\kern(for accent) 1.0"))],
                         [("font", -18200), ("explicit", 131072), ("accent", 65536)])

    def test_math_whatsits_and_the_ignored(self):
        self.assertEqual(W.parse_item("\\mathon").text, "on")
        self.assertEqual(W.parse_item("\\mathoff, surrounded 1.0").w, 65536)
        self.assertEqual(W.parse_item("\\pdfcolorstack 0 set {0 g 0 G}").text, (0, "set", "0 g 0 G"))
        self.assertEqual(W.parse_item("\\special{papersize=93.19337pt,34.0pt}").text, "papersize=93.19337pt,34.0pt")
        self.assertEqual(W.parse_item("\\discretionary replacing 2").replace, 2)
        self.assertEqual([W.parse_item(t).kind for t in ("\\penalty 10000", "\\mark{x}", "\\write1{y}")],
                         ["penalty", "ignore", "ignore"])

    def test_characters_in_every_printed_form(self):
        got = [(n.font, n.code, n.lig) for n in map(W.parse_item, (
            "\\inkf@ecrm1000 a", "\\inkf@ecrm1000 ^^@", "\\inkf@cmsy10 ^^U", "\\inkf@ecrm1000 ^^e4",
            "\\inkf@ecrm1000 \xe4", "\\inkf@ecrm1000 ^^\\ (ligature fi)", "\\OT1/cmr/m/n/10 1"))]
        self.assertEqual(got, [("inkf@ecrm1000", 97, None), ("inkf@ecrm1000", 0, None), ("inkf@cmsy10", 21, None),
                               ("inkf@ecrm1000", 228, None), ("inkf@ecrm1000", 228, None),
                               ("inkf@ecrm1000", 28, "fi"), ("OT1/cmr/m/n/10", 49, None)])

    def test_refusals_both_ways(self):
        with self.assertRaises(ValueError): W.parse_item("\\leaders 0.0 plus 1.0fil")
        with self.assertRaises(ValueError): W.parse_item("garbage")
        with self.assertRaises(ValueError): W.parse_item("\\glue nonsense")
        self.assertEqual(W.parse_item("\\glue 1.0").w, 65536)


@unittest.skipUnless(HAVE_TREE, "needs the TeX tree (kpsewhich, TFMs, Type 1 fonts)")
class G3_OneNameOneFont(unittest.TestCase):
    def _page(self, ident):
        root = W.Node("hbox"); ch = W.Node("char"); ch.font, ch.code = ident, 65; root.children.append(ch)
        return root, ch

    def test_a_name_for_several_fonts_is_refused_and_a_name_for_one_is_read(self):
        root, ch = self._page("inkf")
        table = {"inkf": [W.FontRef.get("cmr7", 7 << 16), W.FontRef.get("cmr5", 5 << 16)]}
        with self.assertRaises(ValueError): W.resolve_fonts(root, table)
        root, ch = self._page("inkf@cmr7")
        W.resolve_fonts(root, {})
        self.assertEqual((ch.resolved.name, ch.resolved.size), ("cmr7", 7 << 16))
        root, ch = self._page("OT1/cmr/m/n/10")
        W.resolve_fonts(root, {})
        self.assertEqual(ch.resolved.name, "cmr10")


def _logs(tmp):
    """the fixture's pages as two logs: texpage's, and TeX's own listing behind the same fonts' page"""
    blocks = fixture_blocks()
    ours = P.log_text([P.page(b.partition("\n")[0]) for b in blocks])
    first = ours.split("Completed box being shipped out [2]")[0]
    tex = first + "".join("Completed box being shipped out [%d]\n%s\n\n" % (k + 2, b.partition("\n")[2].rstrip("\n"))
                          for k, b in enumerate(blocks))
    out = []
    for name, text in (("ours", ours), ("tex", tex)):
        log, pdf = os.path.join(tmp, name + ".log"), os.path.join(tmp, name + ".pdf")
        with open(log, "w", encoding="latin-1") as fh: fh.write(text)
        W.write(W.parse(log), pdf)
        out.append(pdf)
    return out, len(blocks)


@unittest.skipUnless(HAVE_TREE, "needs the TeX tree (kpsewhich, TFMs, Type 1 fonts)")
class G1_StretchedGlue(unittest.TestCase):
    def test_a_stretched_box_sets_by_the_exact_ratio_not_the_printed_one(self):
        """the listing prints a glue set ratio to five places; with 10fil of stretch that is off by several sp, and
        the writer recomputes the ratio from the box's width (exact_glue_set)"""
        f = W.FontRef.get("cmr10", 10 << 16).tfm
        wa, wb, tot = f.width(97), f.width(98), 2 * 10 * 65536
        for w in range(100 << 16, (100 << 16) + 400, 7):
            r = (w - wa - wb) / tot
            shown = W.sp(P.print_scaled(int(round(65536 * r)))) / 65536.0
            if abs(round(shown * tot) - round(r * tot)) >= 2: break
        else: self.fail("no width where the printed ratio is off")
        lines = ["\\hbox(6.94444+0.0)x%s, glue set %sfil" % (P.print_scaled(w), P.print_scaled(int(round(65536 * r)))),
                 ".\\glue 0.0 plus 10.0fil", ".\\OT1/cmr/m/n/10 a", ".\\glue 0.0 plus 10.0fil", ".\\OT1/cmr/m/n/10 b"]
        root, _ = W.parse_box_tree(lines, 0)
        W.resolve_fonts(root, {})
        chars = [op for op in W.layout(root) if op[0] == "char"]
        self.assertEqual(chars[1][3], w - wb)                    # b ends flush at the box's right edge
        self.assertNotEqual(chars[1][3], wa + round(shown * tot))

    def test_a_justified_line_sets_its_finite_glue(self):
        """a paragraph's line is packed to \\hsize over finite glue, and the listing prints the set with no order
        ("glue set 0.36328"); read as no set, the line was laid out at its natural width (faceset, 2026-12-29: 70 %
        of a page's ink off Ghostscript's). Stretched and shrunk, b ends flush at the box's right edge"""
        f = W.FontRef.get("cmr10", 10 << 16).tfm
        wa, wb, g, st, sh = f.width(97), f.width(98), 3 << 16, 2 << 16, 1 << 16
        for sign, w in ((1, wa + wb + g + st // 2), (-1, wa + wb + g - sh // 2)):
            lines = ["\\hbox(6.94444+0.0)x%s, glue set %s0.5" % (P.print_scaled(w), "- " if sign < 0 else ""),
                     ".\\OT1/cmr/m/n/10 a", ".\\glue 3.0 plus 2.0 minus 1.0", ".\\OT1/cmr/m/n/10 b"]
            root, _ = W.parse_box_tree(lines, 0)
            self.assertEqual((root.glue_sign, root.glue_order), (sign, 0))
            W.resolve_fonts(root, {})
            chars = [op for op in W.layout(root) if op[0] == "char"]
            self.assertEqual(chars[1][3], w - wb)
            self.assertNotEqual(chars[1][3], wa + g)               # the natural width

def _contents(pdf):
    """the page content streams' text, in file order"""
    with open(pdf, "rb") as fh: data = fh.read()
    out = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        try: out.append(zlib.decompress(m.group(1)).decode("latin-1"))
        except zlib.error: out.append(m.group(1).decode("latin-1"))
    return out


@unittest.skipUnless(HAVE_TREE, "needs the TeX tree (kpsewhich, TFMs, Type 1 fonts)")
class G2_TheListingDecides(unittest.TestCase):
    def test_every_colour_switch_reaches_the_page(self):
        """grey renders cannot see the judge's maths colour (0 0 0.004 rg is black in grey): count it in the streams"""
        with tempfile.TemporaryDirectory() as tmp:
            (ours, _), n = _logs(tmp)
            with open(os.path.join(tmp, "ours.log"), encoding="latin-1") as fh: log = fh.read()
            streams = "".join(_contents(ours))
        on = log.count("{0 0 0.004 rg 0 0 0.004 RG}")
        self.assertGreater(on, n)                               # every page's frame, and the inline maths
        self.assertEqual(streams.count("0 0 0.004 rg 0 0 0.004 RG"), on)
        self.assertEqual(streams.count("0 g 0 G"), log.count("{0 g 0 G}"))

    def test_tex_listing_and_ours_give_the_same_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            (ours, tex), n = _logs(tmp)
            with open(ours, "rb") as a, open(tex, "rb") as b: self.assertEqual(a.read(), b.read())
        self.assertEqual(n, 15)


@unittest.skipUnless(HAVE_TREE and shutil.which("pdftoppm"), "needs the TeX tree and pdftoppm")
class G1_RendersEqualPdfTeX(unittest.TestCase):
    def test_every_line_page_renders_as_pdftex_renders_it(self):
        """page 1 is the fonts' page: TeX's lists every font it loaded, ours the fonts the pages use"""
        with tempfile.TemporaryDirectory() as tmp:
            (ours, _), n = _logs(tmp)
            bad = []
            for p in range(2, n + 2):
                a, b = (subprocess.run(["pdftoppm", "-gray", "-r", "300", "-f", str(p), "-l", str(p), f],
                                       capture_output=True, check=True).stdout
                        for f in (ours, os.path.join(FIX, "texpage-shipped.pdf")))
                if a != b: bad.append(p)
            self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
