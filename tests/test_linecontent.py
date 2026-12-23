"""`linecontent.line_content`, reading.md section 7 (coordinator,
2026-12-23): parsers read `text`, and `text_display` only on the
kinds of line MathPix leaves `text` empty on. Both sides of each rule
are asserted, and every parse branch fires once."""
import importlib.util
import json
import pathlib
import sys
import tempfile
import unittest

from inkdrill.linecontent import FROM_DISPLAY, line_content


class LC_1_TextNeverDisplay(unittest.TestCase):
    def test_G1_an_ordinary_line_gives_its_text(self):
        ln = {"type": "text", "text": r"see \(x\)", "text_display": "\\title{see \\(y\\)}"}
        self.assertEqual(line_content(ln), r"see \(x\)")

    def test_G1_an_ordinary_line_with_empty_text_gives_nothing(self):
        for t in ("text", "list_item", "title", "simple_cell"):
            self.assertEqual(line_content({"type": t, "text": "", "text_display": r"\(D\)"}), "", t)
        self.assertEqual(line_content({"type": "text"}), "")

    def test_G2_the_words_of_a_spanning_cell_or_a_form_field(self):
        for t in ("table_spanning_cell", "table_split_cell", "form_field"):
            self.assertEqual(line_content({"type": t, "text": "", "text_display": "\n Total \n"}), "Total", t)

    def test_G2_a_qed_symbol(self):
        self.assertEqual(line_content({"type": "qed_symbol", "text": "",
                                       "text_display": r"\(\square\)"}), r"\(\square\)")

    def test_G2_a_figure_url_is_not_text(self):
        for t in ("diagram", "chart"):
            self.assertEqual(line_content({"type": t, "text": "",
                                           "text_display": "https://cdn.example/x.jpg"}), "", t)

    def test_G2_a_listed_type_with_text_gives_its_text(self):
        for t in sorted(FROM_DISPLAY):
            self.assertEqual(line_content({"type": t, "text": "a", "text_display": "b"}), "a", t)

    def test_the_kinds_are_the_contracts(self):
        self.assertEqual(FROM_DISPLAY, {"table_spanning_cell", "table_split_cell", "qed_symbol",
                                        "form_field", "diagram", "chart"})


def _measure():
    p = pathlib.Path(__file__).resolve().parent.parent / "tools" / "premise" / "measure.py"
    spec = importlib.util.spec_from_file_location("_m_lc", p)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["_m_lc"] = mod
    spec.loader.exec_module(mod)
    return mod


class LC_2_ParagraphReaderLines(unittest.TestCase):
    """measure.py's `_par_reader_lines` read `text_display or text`."""

    def test_a_differing_text_display_changes_nothing(self):
        M = _measure()
        lines = [{"type": "text", "region": {"top_left_y": 10 * i}, "text": f"line {i} of prose"}
                 for i in range(6)]
        with tempfile.TemporaryDirectory() as td:
            got = []
            for name, every in (("A", None), ("B", 2)):
                d = pathlib.Path(td, name); d.mkdir()
                pg = {"page": 1, "page_width": 100,
                      "lines": [dict(ln, **({"text_display": "\\title{other words}"}
                                            if every and i % every == 0 else {}))
                                for i, ln in enumerate(lines)]}
                (d / f"{name}.lines.json").write_text(json.dumps({"pages": [pg]}))
                got.append(M._par_reader_lines(d))
        self.assertEqual(got[0], got[1])
        self.assertEqual(got[0][0]["n"], M._par_norm("line 0 of prose"))


if __name__ == "__main__":
    unittest.main()
