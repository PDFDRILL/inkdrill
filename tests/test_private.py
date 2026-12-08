"""inkdrill.private: the owner's private documents are dropped by folder name before anything inside them is opened"""
import ast
import builtins
import os
import pathlib
import re
import tempfile
import unittest
from unittest import mock

from inkdrill import private

ROOT = pathlib.Path(__file__).resolve().parent.parent
#: the invoice: its folder name is known only by its id, so the tests name a stand-in folder and give it that role
INVOICE = "Rechnung 2026-07 Kunde (privat) – Scan"


class PrivateIds(unittest.TestCase):
    def test_the_list_is_drillgroups(self):
        self.assertEqual(private.PRIVATE_DOCS,
                         {"lib:9027b2a8b957", "scan-20260723-1130", "scan_20260530_213608"})

    def test_doc_id_is_of_the_name_as_board_draw_makes_it(self):
        self.assertEqual(private.doc_id("2004.05631v1"), "2004.05631v1")
        self.assertEqual(private.doc_id("arxiv.2002.06055"), "arxiv.2002.06055")
        long = "Infineon-motorcontrol_handbook-v01"
        self.assertEqual(private.doc_id(long), "lib:" + __import__("hashlib").sha256(long.encode()).hexdigest()[:12],
                         "over 20 characters: the hash of the NAME")
        self.assertEqual(private.doc_id("kolbe2018hubbard"), private.doc_id("kolbe2018hubbard"))
        self.assertTrue(private.doc_id("no digits here").startswith("lib:"))

    def test_private_by_name(self):
        for n in ("scan-20260723-1130", "scan_20260530_213608", "x scan_20260530_213608 y",
                  "lib_9027b2a8b957-p0003", "lib:9027b2a8b957"):
            self.assertTrue(private.is_private(n), n)
        for n in ("arxiv.2002.06055", "scan-20260723-1131", "lib_9027b2a8b958-p0003", "2004.05631v1"):
            self.assertFalse(private.is_private(n), n)
        with mock.patch.object(private, "PRIVATE_DOCS", private.PRIVATE_DOCS | {private.doc_id(INVOICE)}):
            self.assertTrue(private.is_private(INVOICE))


class NeverOpened(unittest.TestCase):
    """a library with the invoice's folder in it: the walk lists the library and never lists, stats or opens the
    invoice's folder or anything under it"""

    def test_the_invoice_folder_is_never_opened(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as lib:
            for n in (INVOICE, "arxiv.2002.06055", "2004.05631v1"):
                os.makedirs(os.path.join(lib, n))
                with open(os.path.join(lib, n, n + ".lines.json"), "w") as fh:
                    fh.write("{}")
            bad = os.path.join(lib, INVOICE)
            touched = []

            def guard(real):
                def f(p, *a, **k):
                    if os.fspath(p).startswith(bad):
                        touched.append((real.__name__, os.fspath(p)))
                    return real(p, *a, **k)
                return f
            with mock.patch.object(private, "PRIVATE_DOCS", private.PRIVATE_DOCS | {private.doc_id(INVOICE)}), \
                    mock.patch.object(builtins, "open", guard(builtins.open)), \
                    mock.patch.object(os, "stat", guard(os.stat)), \
                    mock.patch.object(os, "scandir", guard(os.scandir)), \
                    mock.patch.object(os, "listdir", guard(os.listdir)):
                names = private.library_names(lib)
                dirs = private.library_dirs(lib)
                files = private.library_glob(lib, "*.lines.json")
            self.assertEqual(names, ["2004.05631v1", "arxiv.2002.06055"])
            self.assertEqual([d.name for d in dirs], names)
            self.assertEqual([f.parent.name for f in files], names)
            self.assertEqual(touched, [])
            # the other side: unguarded, the same walk does reach it
            self.assertIn(INVOICE, [d.name for d in private.library_dirs(lib)])


class EveryLibraryWalkIsFiltered(unittest.TestCase):
    """a tool or test that walks the library (or a tree of per-document folders) does it through `private`: no
    iterdir, listdir or glob("*/...") over a root in a file that names the library and does not import private"""

    WALK = re.compile(r"\.iterdir\(\)|os\.listdir\(|\.glob\(\s*[\"']\*/")
    LIBRARY = re.compile(r"pdfdrill-library|--library|INKDRILL_CORPUS|inkdrill-marks")
    #: walks that are inside one document's folder or over the judge's own work trees, never over the library
    INSIDE = {"tools/cropdiff.py", "tools/formulafind.py", "tools/lengthfloor.py", "tools/scriptink.py",
              "tools/outsidelabels.py", "tools/glyphangle.py", "tools/b1_measure.py", "tools/step6_measure.py",
              "tools/warpbench.py", "tools/overrun.py", "tools/ruledeficit.py", "tools/threeway.py",
              "tools/reportcompare.py", "tools/lines-audit/detector_set.py", "tools/profile/decode_vs_nest.py",
              "tools/profile/layers.py", "tools/profile/sweeps_per_page.py", "tests/test_type1_corpus.py",
              "tests/test_source_truth_corpus.py"}

    def test_walkers_import_private(self):
        missing = []
        for p in sorted(list((ROOT / "tools").rglob("*.py")) + list((ROOT / "tests").glob("*.py"))):
            rel = p.relative_to(ROOT).as_posix()
            src = p.read_text(errors="replace")
            if rel in self.INSIDE or rel == "tests/test_private.py":
                continue
            if self.LIBRARY.search(src) and self.WALK.search(src):
                tree = ast.parse(src)
                if not any(isinstance(n, ast.ImportFrom) and n.module == "inkdrill"
                           and any(a.name == "private" for a in n.names) for n in tree.body):
                    missing.append(rel)
        self.assertEqual(missing, [])

    def test_the_guard_can_fail(self):
        src = 'L = "~/pdfdrill-library"\nfor d in L.iterdir(): pass\n'
        self.assertTrue(self.LIBRARY.search(src) and self.WALK.search(src))


if __name__ == "__main__":
    unittest.main()
