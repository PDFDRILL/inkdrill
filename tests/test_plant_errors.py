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
                                       "swap-other", "swap-similar"])
        self.assertIn("\\tfrac", got["frac"])
        self.assertIn("\\mathrm{", got["face"])
        self.assertNotIn("\\,", got["maths-space"])
        self.assertEqual(got["sign"].count("-"), 1)
        self.assertLess(len(got["script-drop"]), len(FORMULA))
        self.assertEqual(len(got["merge"]), len(FORMULA) - 1)
        for k, t in got.items():
            self.assertNotEqual(t, FORMULA, k)

    def test_text_lines_take_no_maths_plants(self):
        self.assertEqual(sorted(P.plants(TEXT, False)), ["merge", "swap-other", "swap-similar"])

    def test_command_names_are_never_planted_into(self):
        for k, f in P.plants("\\(\\alpha\\)", True).items():
            self.assertIn("\\alpha", f(random.Random(1)), k)

    def test_a_seed_repeats_the_plants(self):
        a = {k: f(random.Random(3)) for k, f in P.plants(FORMULA, True).items()}
        b = {k: f(random.Random(3)) for k, f in P.plants(FORMULA, True).items()}
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
