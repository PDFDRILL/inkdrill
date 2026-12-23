"""kpse: kpsewhich's answers kept on disk, valid while the TeX tree they rest on is unchanged.

No real kpsewhich: `_ask` is replaced by a counter over a fake tree, so each test sees exactly which names reached
the program. The watched files are real files in a scratch directory, so G2's stat comparison runs as it does."""
from __future__ import annotations

import os
import tempfile
import unittest

from inkdrill import kpse


class KpseCache(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="test-kpse-")
        d = self.tmp.name
        self.lsr = os.path.join(d, "ls-R")
        self.found = os.path.join(d, "cmr10.pfb")
        for p in (self.lsr, self.found):
            with open(p, "w") as fh:
                fh.write("x\n")
        self.asked = []
        self.saved = (kpse.DIR, kpse._ask, kpse._watched, kpse._STORE)
        kpse.DIR = os.path.join(d, "work", "cache")       # does not exist yet: the first answer makes it
        kpse._ask = self.ask
        kpse._watched = lambda: {self.lsr: kpse._stat(self.lsr)}
        self.fresh()

    def tearDown(self):
        kpse.DIR, kpse._ask, kpse._watched, kpse._STORE = self.saved
        kpse.which.cache_clear()
        self.tmp.cleanup()

    def ask(self, names):
        self.asked.append(names)
        return "".join(self.found + "\n" for n in names if n == "cmr10.pfb")

    def fresh(self):
        """a new process: nothing in memory, only what is on disk"""
        kpse._STORE = None
        kpse.which.cache_clear()

    def test_G1_answer_is_kpsewhichs_and_second_process_does_not_ask(self):
        self.assertEqual(kpse.which("cmr10.pfb"), self.found + "\n")
        self.assertEqual(kpse.which("nosuch.pfb"), "")
        self.fresh()
        self.assertEqual(kpse.which("cmr10.pfb"), self.found + "\n")
        self.assertEqual(kpse.which("nosuch.pfb"), "")
        self.assertEqual(self.asked, [("cmr10.pfb",), ("nosuch.pfb",)])

    def test_G1_names_together_are_their_own_question(self):
        kpse.which("cmr10.pfb")
        self.fresh()
        self.assertEqual(kpse.which("nosuch.pfb", "cmr10.pfb"), self.found + "\n")
        self.assertEqual(self.asked, [("cmr10.pfb",), ("nosuch.pfb", "cmr10.pfb")])

    def test_G2_changed_tree_misses_by_itself(self):
        kpse.which("cmr10.pfb")
        st = os.stat(self.lsr)
        with open(self.lsr, "a") as fh:                    # mktexlsr after an install: ls-R changes
            fh.write("y\n")
        os.utime(self.lsr, ns=(st.st_atime_ns, st.st_mtime_ns + 10 ** 9))
        self.fresh()
        kpse.which("cmr10.pfb")
        self.assertEqual(len(self.asked), 2)
        self.fresh()                                       # and the new tree's answer is kept in turn
        kpse.which("cmr10.pfb")
        self.assertEqual(len(self.asked), 2)

    def test_G2_other_environment_is_another_cache(self):
        kpse.which("cmr10.pfb")
        os.environ["TEXMFHOME"] = os.path.join(self.tmp.name, "elsewhere")
        try:
            self.fresh()
            kpse.which("cmr10.pfb")
        finally:
            del os.environ["TEXMFHOME"]
        self.assertEqual(len(self.asked), 2)
        self.assertEqual(len(os.listdir(kpse.DIR)), 2)

    def test_G3_answer_naming_a_gone_file_is_asked_again(self):
        kpse.which("cmr10.pfb")
        os.remove(self.found)
        self.fresh()
        kpse.which("cmr10.pfb")
        self.assertEqual(len(self.asked), 2)

    def test_G4_broken_or_missing_cache_file_is_only_slower(self):
        kpse.which("cmr10.pfb")
        (f,) = os.listdir(kpse.DIR)
        with open(os.path.join(kpse.DIR, f), "w") as fh:
            fh.write('{"watch": {')                         # half a file
        self.fresh()
        self.assertEqual(kpse.which("cmr10.pfb"), self.found + "\n")
        self.assertEqual(len(self.asked), 2)
        self.assertEqual([x for x in os.listdir(kpse.DIR) if x.endswith(".part")], [])

    def test_G4_unwritable_cache_directory_still_answers(self):
        kpse.DIR = os.path.join(self.found, "cache")        # under a file: cannot be made
        self.assertEqual(kpse.which("cmr10.pfb"), self.found + "\n")
        self.fresh()
        self.assertEqual(kpse.which("cmr10.pfb"), self.found + "\n")
        self.assertEqual(len(self.asked), 2)


if __name__ == "__main__":
    unittest.main()
