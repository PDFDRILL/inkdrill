"""linecontent.py -- the one reader of a lines.json line's content.

`contracts/reading.md` section 7 (coordinator, 2026-12-23): parsers read
`text`, never `text_display` directly. `text_display` is a presentation
string -- the same content wrapped in the document's own LaTeX
(`\\title{...}`, `\\author{...}`) and leading newlines -- and a reader
that writes it on every line (pdfreader will) would silently change what
a `text_display or text` parser sees.

One named exception: MathPix writes `text: ""` and the content only in
`text_display` on a few kinds of line. For those alone the content comes
from `text_display`, here and nowhere else:

  * `table_spanning_cell`, `table_split_cell`, `form_field` -- the
    words, stripped;
  * `qed_symbol` -- the mark, `\\(\\square\\)`;
  * `diagram`, `chart` -- an image URL, which is not text: `""`.

G1  A line whose type is not one of these gives its `text` (or `""`),
    whatever its `text_display` holds.
G2  One of these with a non-empty `text` gives that `text`; with an
    empty one, the typed content above.
"""
from __future__ import annotations

#: The types MathPix writes with `text: ""` and the content in
#: `text_display` (reading.md section 7), and the parse of each.
_WORDS = frozenset({"table_spanning_cell", "table_split_cell", "form_field", "qed_symbol"})
_IMAGE = frozenset({"diagram", "chart"})
FROM_DISPLAY = _WORDS | _IMAGE


def line_content(ln: dict) -> str:
    """The content of one lines.json line, as text (G1, G2)."""
    text = ln.get("text") or ""
    if text or ln.get("type") not in FROM_DISPLAY:
        return text
    if ln.get("type") in _IMAGE:
        return ""
    return (ln.get("text_display") or "").strip()
