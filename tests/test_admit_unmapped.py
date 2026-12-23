"""tools/admit_unmapped.py: the three conditions, the decision from the list's own numbers, and the judge's reading
of the committed list"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import admit_unmapped as A  # noqa: E402
from inkdrill import judge, private  # noqa: E402

OUT = """# page 1: family unmapped, 3 lines, A chars 9
G L0 a a 1 0 0 0 0 - - F 1 2 3 4 0.000 -
G L0 b b 1 90 20 40 1 - - F 1 2 3 4 0.000 g
G L1 c d 0 90 20 40 1 - - F 1 2 3 4 0.000 g
G L2 e e 1 0 0 0 0 - - F 1 2 3 4 0.000 -
U L2 A x 100 200 110 210
JUDGE1 a_glyphs 9 a_unpaired 1 glyph 2
STATUS OK
"""


def rec(rate=0.01, planted=None, shared=(0, 1000)):
    planted = planted or {"swap": [20, 20], "text-face": [10, 10]}
    return {"columns": {"mathpix": {"rate": rate, "planted": planted}, "ours": {"rate": rate, "planted": planted}},
            "shared_unpaired": list(shared)}


def setUpModule():
    """these tests read only what is in the repository or made here: the local list (inkdrill.private) is not asked for"""
    ids = os.path.join(os.path.dirname(os.path.abspath(__file__)), "no-listed-documents.txt")
    p = mock.patch.dict(os.environ, {"INKDRILL_PRIVATE_IDS": ids})
    p.start()
    unittest.addModuleCleanup(p.stop)


class Measures(unittest.TestCase):

    def test_agree_rate_counts_only_agreeing_lines(self):
        # L0 agrees (one finding of two pairs); L1 has another character; L2 has an unpaired glyph
        self.assertEqual(A.agree_rate(OUT), (0.5, 1, 2))
        self.assertIsNone(A.agree_rate(OUT.replace("STATUS OK", "STATUS FONT_UNMAPPED")))
        self.assertIsNone(A.agree_rate("# page 1: scan route\nJUDGE1 a_glyphs 1\n"))

    def test_unpaired_page_glyphs_by_place(self):
        self.assertEqual(A.unpaired_page_glyphs(OUT), {("x", 12, 25)})
        self.assertEqual(A.a_glyphs(OUT), 9)

    def test_percentile(self):
        self.assertEqual(A.percentile([0.1, 0.2, 0.3, 0.4], 0.5), 0.3)


class Decide(unittest.TestCase):
    REF = 0.0669

    def test_a_page_that_meets_all_three_is_admitted(self):
        self.assertEqual(A.decide(rec(), self.REF), (True, []))

    def test_each_condition_fires(self):
        self.assertFalse(A.decide(rec(rate=0.0811), self.REF)[0], "false findings above the mapped p95")
        self.assertFalse(A.decide(rec(planted={"swap": [20, 20], "text-face": [14, 17]}), self.REF)[0], "text-face 82 %")
        self.assertFalse(A.decide(rec(planted={"swap": [2, 2]}), self.REF)[0], "too few plants to tell")
        self.assertFalse(A.decide(rec(shared=(198, 2616)), self.REF)[0], "the judge's own unpaired glyphs")
        self.assertTrue(A.decide(rec(shared=(18, 3142)), self.REF)[0], "0.6 % shared: admitted")

    def test_every_column_must_pass(self):
        r = rec()
        r["columns"]["ours"]["rate"] = 0.2
        ok, why = A.decide(r, self.REF)
        self.assertFalse(ok)
        self.assertTrue(any(w.startswith("ours:") for w in why), why)
        r["columns"]["ours"]["rate"] = None
        self.assertFalse(A.decide(r, self.REF)[0], "a column with no text-agreeing line says nothing")


class CommittedList(unittest.TestCase):

    def test_the_list_is_reproduced_from_its_own_numbers(self):
        with open(judge.ADMITTED, encoding="utf-8") as fh:
            doc = json.load(fh)
        ref = doc["reference"]["rate"]
        self.assertEqual(doc["conditions"], {"plant_min": A.PLANT_MIN, "plant_floor": A.PLANT_FLOOR,
                                             "plant_kinds": list(A.PLANT_KINDS), "shared_max": A.SHARED_MAX})
        self.assertTrue(doc["pages"])
        for p in doc["pages"]:
            self.assertEqual(A.decide(p, ref), (p["admitted"], p["why_not"]), p["key"])

    @unittest.skipUnless(private.LIST.exists(), "no local list")
    def test_no_listed_document_is_in_it(self):
        with mock.patch.dict(os.environ, {"INKDRILL_PRIVATE_IDS": str(private.LIST)}):
            with open(judge.ADMITTED, encoding="utf-8") as fh:
                keys = [p["key"] for p in json.load(fh)["pages"]]
            self.assertEqual([k for k in keys if private.holds_private(k)], [])

    def test_the_judge_reads_a_list(self):
        keep = judge.ADMITTED
        with tempfile.TemporaryDirectory(prefix="test-admit-") as d:
            pdf = os.path.join(d, "p.pdf")
            with open(pdf, "wb") as fh:
                fh.write(b"%PDF-1.4 test")
            lst = os.path.join(d, "list.json")
            sha = judge._sha256(pdf)
            with open(lst, "w") as fh:
                json.dump({"pages": [{"sha256": sha, "page": 3, "admitted": True},
                                     {"sha256": sha, "page": 4, "admitted": False}]}, fh)
            try:
                judge.ADMITTED = lst
                self.assertTrue(judge.admitted(pdf, 3))
                self.assertFalse(judge.admitted(pdf, 4), "measured and refused")
                self.assertFalse(judge.admitted(pdf, 5), "not measured")
            finally:
                judge.ADMITTED = keep


if __name__ == "__main__":
    unittest.main()
