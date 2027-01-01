"""Which modules the CLI can actually reach (A3).

A module can be built, tested, measured and correct, and still not run:
`mathstruct.group()` was fixed while unreachable from `__main__`, so a
downstream re-run was byte-identical and correctly so. Nothing failed,
because nothing was wrong -- the fix simply could not get to the file.

This test makes that visible at commit time. It is a WRITTEN DECISION,
not a snapshot: every module off the CLI path carries the reason it is
off it, so adding a module means stating which side it is on and why,
and wiring one in means deleting its reason.

Imports are read with `ast` rather than by importing, so a module with
an expensive import or an optional dependency cannot distort the graph.
"""

import ast
import pathlib
import unittest

_PKG = pathlib.Path(__file__).resolve().parents[1] / "inkdrill"

#: Modules deliberately NOT on the CLI path, each with its reason.
#: A reason is a claim about scope, and a wrong one is a bug report.
OFF_THE_CLI_PATH = {
    "judge": "the inkcmp judge (T-0148), its own command bin/inkcmp-judge: "
             "it compares a lines.json reading with a born-digital PDF and "
             "needs the PDF, pdflatex, mutool and poppler, not a page raster",
    "setter": "a text-only reading set in the page's own font program "
              "(bin/inkcmp-judge, through judge), not by pdflatex",
    "kpse": "kpsewhich asked once per name (bin/inkcmp-judge, through judge, ownfont and setter)",
    "tool": "external tools run so that a dead one raises (bin/inkcmp-judge, through judge, rects, ownfont, setter, "
            "kpse, textpos and scanjudge)",
    "ownfont": "the page's own text programs as pdflatex text faces "
               "(bin/inkcmp-judge, through judge)",
    "textpos": "the judge's glyph origins from the PDF's text operators "
               "(bin/inkcmp-judge, through judge): mutool rounds /Widths",
    "scanjudge": "the judge's scan route for a page with no glyph layer "
                 "(bin/inkcmp-judge --route scan, through judge)",
    "cellshape": "the scan route's cell test, a sign or letter for another (through scanjudge)",
    "reference": "a compiled reference (Gemini's LaTeX) judged against a scan beside MathPix: its own command "
                 "bin/inkcmp-reference, through judge's scan route (coordinator, 2026-12-23)",
    "linecontent": "the one reader of a line's content (reading.md section 7, 2026-12-23), for the tools "
                   "formulafind and measure.py; the CLI reads a raster, not a lines.json",
    "formulaink": "a formula's readings against its image by ink, T-0179: "
                  "its own command bin/inkcmp-formula over pdfdrill's batch PDFs",
    "rects": "one residual per equation rectangle, T-0158 "
             "(bin/inkcmp-judge --rects, through judge)",
    "band": "the parallel sweep tier; the CLI does one page at a time "
            "and U8's band tier was measured into the ground",
    "domains": "the Gardenfors design test; an analysis tool for adding "
               "a dimension, not a per-page step",
    "font": "font inventory from a PDF; the CLI reads a raster",
    "gold": "pdfminer alignment; needs the PDF, not the page image",
    "relate": "the maths layer; candidate edges need symbol identity "
              "downstream and nothing consumes them",
    "rewrite": "the maths layer; consumes `relate` output",
    "sched": "multi-page scheduling; the CLI is serial by design",
    "seam": "curved gutters; measured and not wired into `page_lines`",
    "trace": "boundary contours; nothing in lines.json carries a "
             "polygon yet, and the consumer has not asked for one",
    "skeleton": "Zhang-Suen thinning and the junction count (491); "
                "measured across six typeface families and NOT wired "
                "in, because 4 of 20 glyphs change their count with "
                "size and italic J gains a HOLE between 80 and 160 px "
                "-- same standing as typeface and qc, a channel that "
                "exists before a consumer asks for it",
    "typeface": "weight/slant/serif signals; measured, and no lines.json "
                "field carries them yet -- same standing as qc",
    "cellrect": "a table cell's rect from EMITTED rule positions (602). "
                "Off the page-measuring CLI for the same reason as "
                "rowjoin: it converts numbers a typesetter knows into "
                "raster pixels and never looks at ink. It is the "
                "consumer half of 601's spec, written before the "
                "emitter so the spec could be checked -- 493 cells on "
                "five pages agreed with `_table_cells` to within 1 px "
                "on every edge, and the check found a constant "
                "off-by-one in it first",
    "private": "the owner's private documents, dropped by folder name "
               "before a library walk opens anything (coordinator, "
               "2026-12-08). Its consumers are the tools and corpus "
               "tests that walk the library; the CLI reads one page",
    "texmath": "TeX's maths layout from tex.web, the first half of setting "
               "a reading's lines without pdflatex (coordinator, "
               "2026-12-27). Its consumer, a PDF writer, is not in this "
               "repository (GPL rule): until the clean-room writer exists "
               "it is held only against TeX's \\showbox",
    "latexmath": "LaTeX maths source to texmath's noads; same standing as "
                 "texmath",
    "pdfwrite": "the clean-room PDF writer (docs/cleanroom/pdfwrite-brief.md); "
                "reaches the judge with texpage, as a compiler beside pdfTeX",
    "texpage": "a reading line's page as the scan judge's group document "
               "ships it (standalone varwidth, border, page box); same "
               "standing as texmath until the clean-room writer lands",
    "synth": "synthetic scan pages with exact per-glyph truth (coordinator, "
             "2026-12-27, owner decision drillgroup 627d70c7); its own entry "
             "point, python3 -m inkdrill.synth, makes training and realism "
             "pages, not readings",
    "synthtext": "synth's content (own word lists, formula grammar); same "
                 "standing as synth",
    "unitscore": "layer B: a reader's symbol units scored against synth's "
                 "owner map (coordinator 2026-12-28, the per-layer CLIs); "
                 "its own entry point, python3 -m inkdrill.unitscore",
    "lscore": "layer L: a reader's maths extents in its line text against "
              "synth's formulas (coordinator 2026-12-28); its own entry "
              "point, python3 -m inkdrill.lscore",
    "rtscore": "layer R/T: a reader's display relations scored against "
               "synth's truth tree (coordinator 2026-12-28); its own entry "
               "point, python3 -m inkdrill.rtscore",
    "fonttable": "one degraded reference page per font (glyphdrill3-d0's "
                 "font layer, 2026-12-28); its own entry point, python3 -m "
                 "inkdrill.fonttable; same standing as synth",
    "aarender": "polygons to anti-aliased coverage and the scan noise model "
                "for synth; same standing as synth",
    "vf": "virtual fonts (Times' ptmr8t over ptmr8r) run as the driver "
          "runs them, so synth can draw Times; same standing as synth",
    "texline": "a LaTeX text line set as TeX's horizontal mode sets it "
               "(tex.web main loop, LaTeX's T1 tables); same standing as "
               "texmath",
    "rowjoin": "the report-row identifier join (597). Deliberately off "
               "the page-measuring CLI: it joins a table MANIFEST to a "
               "report's TEXT LAYER and touches no ink, so it has no "
               "place in `page_lines`. Its consumer is the report "
               "harness in tools/, which supplies the text -- the "
               "module itself reads no file and starts no process, "
               "which is what lets the three extraction traps be "
               "tested without a PDF",
}


def _local_imports(path: pathlib.Path) -> set[str]:
    """Package-local modules imported by one file, by AST."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level == 1 and node.module:
                out.add(node.module.split(".")[0])
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("inkdrill."):
                    out.add(alias.name.split(".")[1])
    return out


def reachable_from(entry: str = "__main__") -> set[str]:
    seen: set[str] = set()
    stack = [entry]
    while stack:
        name = stack.pop()
        if name in seen:
            continue
        seen.add(name)
        path = _PKG / f"{name}.py"
        if path.exists():
            stack.extend(_local_imports(path) - seen)
    return seen


class TA3_1_CliReachability(unittest.TestCase):

    def setUp(self):
        self.reach = reachable_from()
        self.all = {p.stem for p in _PKG.glob("*.py")
                    if p.stem != "__init__"}

    def test_every_module_is_on_one_side_or_the_other(self):
        """No module may be silently unlisted. Adding one forces the
        decision rather than deferring it to an integration phase."""
        unreached = self.all - self.reach
        self.assertEqual(
            unreached, set(OFF_THE_CLI_PATH),
            "a module is unreachable from the CLI with no recorded "
            "reason, or a recorded reason names a module that is now "
            "wired in")

    def test_mathstruct_is_WIRED_IN(self):
        """The case that motivated this file. `group()` turns components
        into glyphs -- `i`, `j`, `:`, umlauts -- and a `lines.json`
        written without it carries 2,125 components where a page has
        about 1,869 glyphs."""
        self.assertIn("mathstruct", self.reach)

    def test_the_emit_chain_is_reachable(self):
        """The spine, asserted explicitly rather than inferred from the
        absence of failures."""
        for name in ("emit", "nest", "sweep", "raster", "aggregate",
                     "pngio", "pnmio", "classify", "reeb", "version"):
            self.assertIn(name, self.reach, name)

    def test_a_reason_is_not_empty(self):
        """A blank reason would pass the set comparison while recording
        nothing, which is the failure mode this file exists to prevent
        one level up."""
        for name, why in OFF_THE_CLI_PATH.items():
            self.assertTrue(why.strip(), name)
            self.assertGreater(len(why), 20, name)


if __name__ == "__main__":
    unittest.main()
