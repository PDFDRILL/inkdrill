"""inkdrill.private: listed documents are dropped by folder name before anything inside them is opened"""
import ast
import builtins
import hashlib
import os
import pathlib
import re
import tempfile
import unittest
from unittest import mock

from inkdrill import private

ROOT = pathlib.Path(__file__).resolve().parent.parent
#: a made-up folder name, listed by its id
INVOICE = "Rechnung 2026-07 Kunde (privat) – Scan"


#: made-up folder names; tests never read the local list
DATED = ("scan-19990101-0101", "scan_19990101_010101")
IDS = ("lib:" + hashlib.sha256(INVOICE.encode()).hexdigest()[:12], *DATED)


class WithList(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.addCleanup(self.dir.cleanup)
        self.path = os.path.join(self.dir.name, "ids.txt")
        p = mock.patch.dict(os.environ, {"INKDRILL_PRIVATE_IDS": self.path})
        p.start()
        self.addCleanup(p.stop)
        self.write("# a comment", "", *IDS)

    def write(self, *lines):
        with open(self.path, "w") as fh:
            fh.write("\n".join(lines) + "\n")


class PrivateIds(WithList):
    def test_doc_id_always_hashes_even_a_short_name(self):
        """coordinator, 2026-12-23: board_draw's short-name pass-through put a folder name into a commit"""
        for n in ("2004.05631v1", "arxiv.2002.06055", "letter2"):
            self.assertEqual(private.doc_id(n), "lib:" + hashlib.sha256(n.encode()).hexdigest()[:12], n)
            self.assertNotIn(n, private.doc_id(n))
        long = "Infineon-motorcontrol_handbook-v01"
        self.assertEqual(private.doc_id(long), "lib:" + hashlib.sha256(long.encode()).hexdigest()[:12],
                         "over 20 characters: the hash of the NAME")
        self.assertTrue(private.doc_id("no digits here").startswith("lib:"))

    def test_private_by_name(self):
        self.assertEqual(private.listed(), set(IDS))
        sha = IDS[0][4:]
        for n in (INVOICE, INVOICE + "-p0003", INVOICE + "-p0003-ours", *DATED, "x %s y" % DATED[1], DATED[0] + "-p0003", DATED[0] + "99",
                  "lib_%s-p0003" % sha, "lib_%s-p0003-ours" % sha, IDS[0]):
            self.assertTrue(private.is_private(n), n)
        for n in ("a/%s/b.pdf" % DATED[0], "lib_%s-p0003" % sha):
            self.assertTrue(private.holds_private(n), n)
        for n in ("arxiv.2002.06055", "scan-19990101-0102", "lib_9999b2a8b958-p0003", "2004.05631v1"):
            self.assertFalse(private.is_private(n), n)
            self.assertFalse(private.holds_private(n), n)

    def test_an_id_matches_a_short_name_with_a_digit_too(self):
        self.write("lib:" + hashlib.sha256(b"letter2").hexdigest()[:12])
        self.assertTrue(private.is_private("letter2"))

    def test_the_list_is_read_again_when_it_changes(self):
        self.assertFalse(private.is_private("another-name-1"))
        self.write("another-name-1", "and-one-more")
        self.assertTrue(private.is_private("another-name-1"))


class NoListNoWalk(WithList):
    """without a usable list nothing is walked"""

    def every_function_stops(self):
        lib = os.path.join(self.dir.name, "library")
        os.makedirs(os.path.join(lib, "arxiv.2002.06055"), exist_ok=True)
        for f in (lambda: private.library_names(lib), lambda: private.library_dirs(lib),
                  lambda: private.library_glob(lib, "*.json"), lambda: private.is_private("arxiv.2002.06055"),
                  lambda: private.holds_private("arxiv.2002.06055")):
            with self.assertRaises(private.ListMissing) as c:
                f()
            self.assertIn(self.path, str(c.exception))

    def test_no_file(self):
        os.remove(self.path)
        self.every_function_stops()

    def test_no_entry_or_a_wrong_one(self):
        for lines in (("",), ("# nothing yet",), ("lib:12",), ("none", "a-name")):
            self.write(*lines)
            self.every_function_stops()

    def test_an_empty_library_stops_too(self):
        os.remove(self.path)
        empty = os.path.join(self.dir.name, "empty")
        os.makedirs(empty)
        with self.assertRaises(private.ListMissing):
            private.library_dirs(empty)

    def test_none_is_a_list(self):
        self.write("none")
        self.assertEqual(private.listed(), frozenset())
        self.assertFalse(private.is_private(INVOICE))

    def test_the_usual_place_is_ignored_by_git(self):
        self.assertEqual(private.LIST, ROOT / "work" / "private-ids.txt")
        self.assertIn("/work/", (ROOT / ".gitignore").read_text().split("\n"))


class NeverOpened(WithList):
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
            with mock.patch.object(builtins, "open", guard(builtins.open)), \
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
            self.write("none")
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
