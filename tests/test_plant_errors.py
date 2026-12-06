"""tools/plant_errors.py: the planted errors are the ones named, only where they apply, and a seed repeats them"""
import random
import sys
import os
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import plant_errors as P  # noqa: E402

FORMULA = "the value \\(x_{1}+y^{2}\\,z\\) holds and \\frac{a}{b}"
TEXT = "Theorem one is long"


class PlantKinds(unittest.TestCase):

    def test_every_kind_plants_what_it_names(self):
        got = {k: f(random.Random(7)) for k, f in P.plants(FORMULA, True).items()}
        self.assertEqual(sorted(got), ["face", "frac", "maths-space", "merge", "script-drop", "script-move", "sign",
                                       "swap-other", "swap-similar", "text-face"])
        self.assertIn("\\tfrac", got["frac"])
        self.assertIn("\\mathrm{", got["face"])
        self.assertNotIn("\\,", got["maths-space"])
        self.assertEqual(got["sign"].count("-"), 1)
        self.assertLess(len(got["script-drop"]), len(FORMULA))
        self.assertEqual(len(got["merge"]), len(FORMULA) - 1)
        for k, t in got.items():
            self.assertNotEqual(t, FORMULA, k)

    def test_text_lines_take_no_maths_plants(self):
        self.assertEqual(sorted(P.plants(TEXT, False)), ["merge", "swap-other", "swap-similar", "text-face"])

    def test_variant_swaps_phi_and_varphi_in_maths(self):
        self.assertEqual(P.plants("\\(\\phi + x\\)", True)["variant"](random.Random(1)), "\\(\\varphi + x\\)")
        self.assertEqual(P.plants("\\(\\varepsilon\\)", True)["variant"](random.Random(1)), "\\(\\epsilon\\)")
        self.assertNotIn("variant", P.plants("\\(\\phiX\\)", True), "not another command")
        self.assertNotIn("variant", P.plants("\\phi in text", False), "maths only")

    def test_spelling_swaps_a_hyphen_and_an_en_dash(self):
        got = P.plants("well-known results", False)["spelling"](random.Random(1))
        self.assertEqual(got, "well\u2013known results")
        self.assertEqual(P.plants("pages 3\u20134 here", False)["spelling"](random.Random(1)), "pages 3-4 here")
        self.assertNotIn("spelling", P.plants("a -- b", False), "a LaTeX en dash is not a hyphen")
        self.assertNotIn("spelling", P.plants("\\(a - b\\)", True), "maths minus: another kind (sign)")

    def test_command_names_are_never_planted_into(self):
        for k, f in P.plants("\\(\\alpha\\)", True).items():
            self.assertIn("\\alpha", f(random.Random(1)), k)

    def test_a_script_move_never_doubles_a_script(self):
        # x_{a}^{b} -> x^{a}^{b} is not LaTeX: the line does not compile, a planter's error, not the reading's
        for seed in range(20):
            got = P.plants("\\(x_{a}^{b}\\)", True).get("script-move")
            self.assertIsNone(got, "both scripts are next to another")
        moved = P.plants("\\(x_{a} + y^{b}\\)", True)["script-move"](random.Random(1))
        self.assertNotIn("}^{", moved.replace(" ", ""))

    def test_a_seed_repeats_the_plants(self):
        a = {k: f(random.Random(3)) for k, f in P.plants(FORMULA, True).items()}
        b = {k: f(random.Random(3)) for k, f in P.plants(FORMULA, True).items()}
        self.assertEqual(a, b)



class TextFace(unittest.TestCase):

    def test_a_word_of_text_takes_another_face(self):
        import random
        o = P.plants("Die Annahme gilt hier.", False)
        self.assertIn("text-face", o)
        got = o["text-face"](random.Random(1))
        self.assertRegex(got, r"\\textbf\{(Die|Annahme|gilt|hier)\}")
        got = P.plants("\\textbf{Satz 1} Die Annahme gilt.", False)["text-face"](random.Random(1))
        self.assertRegex(got, r"\\textit\{(Die|Annahme|gilt)\}", "bold already: italic")
        self.assertNotIn("textit{Satz}", got)

    def test_no_word_in_maths_or_a_command(self):
        self.assertNotIn("text-face", P.plants("\\(abc + def\\)", True))
        self.assertNotIn("text-face", P.plants("\\textbf{x} \\textit{y} Die Annahme", False), "both faces taken")

if __name__ == "__main__":
    unittest.main()
