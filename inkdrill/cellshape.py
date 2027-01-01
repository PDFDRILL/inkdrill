"""cellshape.py -- the scan judge's cell test: a character of a display that the page prints as another one.

Why: the scan route counts ink that is missing, invented or has another number of holes. A minus under an equals sign's
ink, a plus under a minus's, a B under the three pieces a scan broke an x into are none of these: planted in displays,
= as - was charged 8 of 22 times, - as + 1 of 21 and a letter as B 4 of 11 (ledger A20, 2027-01-01).

How: each character the reading set has a cell, the page box its ink was mapped to. The page's ink there, pieces together,
is compared with the character as rendered and with an alphabet of others (cell_templates.json) by size (in em) and by
12 x 12 bitmap. A finding needs evidence FOR another character: the set one fits badly and another of its class fits, by
a margin. Broken or merged ink fits nothing and is no finding.

- The cut: at 128 the thin strokes of a scan are paper (an n without its hook is an o, a phi without its stem too, an
  equals sign with a pale bar a minus); at 200 the bars of an = melt. The set character is given the best of CUTS, and so
  is each other one.
- A cell that is off by a letter holds its neighbour's ink: where a near character of the same reading fits about as well
  as the other one, the map is wrong, not the reading. Not where that character has ink of its own that fits it: an x
  read as B beside another x is still a finding.
- Signs are compared with signs, letters and digits with each other; the same letter in another face is the same (a scan
  tells no face), and O, 0, o and the like are one. Marks (comma, dot, prime, accents), brackets and bars are not tested.
- Where a display has more findings than a share of its cells, or half of its cells do not hold their own character, its
  map does not hold, and none of them counts.
- The other way round: where the ink does fit the character set, and no other better, a finding "invented" (a bar a little
  off its cell) or "holes" (a small sigma whose ring the scan filled) is withdrawn, unless another character claims the ink.

Known limits: the templates are Computer Modern's; a page in another face fits worse, so fewer findings, not wrong ones, are
to be expected, and this is not measured. A sign read as a letter, or a letter as a sign, is not a finding here.
An n read as o or a 0 as 6, near in shape and with the same holes at the lightest cut, is often none.
Displays whose rows are mapped together (a matrix or cases inside) seldom hold their map."""
from __future__ import annotations

import html
import json
import os
import re

#: the page's grey cuts a cell is looked at with
CUTS = (128, 170, 200)
#: a distance: bits of 144 that differ, plus this many per em of height and of width
PER_EM = 120
#: the set character must be this much farther from the ink than the other one (letters; signs)
MARGIN, SIGN_MARGIN = 20, 45
#: but none, only no less, where the ink's number of holes at the lightest cut is the other one's and not the set one's:
#: there a thin stroke closes its ring, an e's bar too, and the holes were right for 77 of 77 c and 47 of 47 e (ibm50c).
#: Not for a set s, whose bows close
RING_MARGIN = 0
#: and the other one at most this far (letters; signs, whose bars a scan thins: an = has stood 30 from its own shape)
FIT, SIGN_FIT = 30, 40
#: a cell this near to its own character is right, whatever else it is near to
SURE = 28
#: a near character of the reading this much worse than the other one, or less, explains the ink as well
NEAR_FIT = 12
#: and that near character has ink of its own where its cell fits at least this well
OWN_FIT = 35
#: near: within this many em of the cell, in x and in y
NEAR = 2.1
#: ink this many em over or under a cell is looked at too (the second bar of an = read as -), unless another cell holds it
REACH = 0.28
#: more findings than this share of a display's tested cells (and more than one): its map does not hold
SHARE = 0.3
#: nor where fewer than this share of them (one aside) hold the character set
HELD = 0.5
SIGNS = frozenset("+−-=<>≤≥±∓×∈≠≡∼≃≈→←⊂∪∩⊗⊕≪≫∝∧")
ALIKE = [frozenset(s) for s in ("0oO", "1lIℓ", "µμ", "∆Δ", "ΩΩ", "εϵ", "φϕ", "vνυ", "κk", "-−", "hħ", "ff")]
_TEMPLATES: dict = {}


def templates() -> dict:
    """{"sign" | "letter": [(character, bitmap, width em, height em, holes)]}"""
    if not _TEMPLATES:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "cell_templates.json"), encoding="utf-8") as fh:
            for kind, char, bits, w, h, holes in json.load(fh):
                _TEMPLATES.setdefault(kind, []).append((char, int(bits, 16), w, h, holes))
    return _TEMPLATES


def kind_of(char: str) -> str | None:
    """the class a character is tested in, None for one that is not"""
    if char in SIGNS:
        return "sign"
    return "letter" if len(char) == 1 and ord(char) < 0x2207 + 1 and (char.isalnum() or char in "∂∇") or char == "∞" else None


def alike(a: str, b: str) -> bool:
    return a == b or any(a in s and b in s for s in ALIKE)


def design(font: str) -> float:
    """a Computer Modern font's size over 10 pt, from its name (CMMI7, SFRM1000); 1.0 above and for other names"""
    m = re.search(r"(\d+)$", (font or "").split("+")[-1])
    z = int(m[1]) if m else 10
    return min(1.0, (z / 100 if z >= 100 else z) / 10) or 1.0


def cells(glyphs: list, placed: list) -> list:
    """[(character, font, its box in the rendering, its box on the page, its rendered components)] of a line: each rendered
    component goes to the smallest glyph box that holds its centre (as scanjudge.char_of). placed: [(component, box)]"""
    got: dict = {}
    for c, q in placed:
        x, y = (c[0] + c[2]) / 2, (c[1] + c[3]) / 2
        hit = [g for g in glyphs if g[1] - 1 <= x <= g[3] + 1 and g[2] - 1 <= y <= g[4] + 1]
        if hit:
            g = min(hit, key=lambda g: (g[3] - g[1]) * (g[4] - g[2]))
            got.setdefault(id(g), (g, []))[1].append((c, q))
    out = []
    for g, ps in got.values():
        r = tuple(f(c[k] for c, _ in ps) for k, f in enumerate((min, min, max, max)))
        q = tuple(f(q[k] for _, q in ps) + d for k, (f, d) in enumerate(((min, 2), (min, 2), (max, -3), (max, -2))))
        out.append((html.unescape(g[0]), g[5], r, q, [c for c, _ in ps]))
    return out


def _holds(q: tuple, x: float, y: float, px: float, py: float) -> bool:
    return q[0] - px <= x <= q[2] + px and q[1] - py <= y <= q[3] + py


def _inks(comps: list, todo: list, n: int, em: float) -> list:
    """the boxes of the page's ink in cell n: all its pieces together, then each piece alone that stands in the cell's middle
    half (a wide character set over a narrow one reaches the neighbour's ink too)"""
    q = todo[n][3]
    mine = []
    for c in comps:
        x, y = (c[0] + c[2]) / 2, (c[1] + c[3]) / 2
        if _holds(q, x, y, 1, REACH * em) and (_holds(q, x, y, 1, 2) or not any(
                m != n and _holds(o[3], x, y, 1, 2) for m, o in enumerate(todo))):
            mine.append(c)
    if not mine:
        return []
    union = tuple(f(c[k] for c in mine) for k, f in enumerate((min, min, max, max)))
    mid, half = (q[0] + q[2]) / 2, (q[2] - q[0]) / 4 + 1
    return [union] + [tuple(c[:4]) for c in mine if len(mine) > 1 and abs((c[0] + c[2]) / 2 - mid) <= half
                      and c[3] - c[1] >= REACH * em]


def weigh(pages: list, glyphs: list, placed: list, snip, scale: float, bitmap) -> list:
    """[(the character set, the one the page's ink fits best, the page box, its rendered components, the distance to the
    character set, to the other one, whether a near character explains the ink, whether its holes are the other one's)] for each tested cell of one display.
    pages: [(the page's components near the line, the page's mask)] by CUTS; snip: the rendered line's mask; scale: page px
    per rendered px; bitmap(mask, x0, y0, x1, y1): the 12 x 12 int"""
    todo = cells(glyphs, placed)
    em = 10 / 72 * 600 * scale
    size = lambda r: ((r[2] - r[0]) * scale / em, (r[3] - r[1]) * scale / em)
    drawn: dict = {}

    def own(m):
        if m not in drawn:
            drawn[m] = (bitmap(snip, *todo[m][2]),) + size(todo[m][2])
        return drawn[m]

    inks_of: dict = {}

    def inks(m):
        if m not in inks_of:
            inks_of[m] = [[(bitmap(mask, *b), (b[2] - b[0]) / em, (b[3] - b[1]) / em, b) for b in _inks(cs, todo, m, em)]
                          for cs, mask in pages]
        return inks_of[m]

    def settled(m, at):
        """character m has ink of its own, apart from the box at, that fits it"""
        return any(far(ink, own(m)) < OWN_FIT and (ink[3][2] <= at[0] or at[2] <= ink[3][0] or ink[3][3] <= at[1]
                                                  or at[3] <= ink[3][1]) for cut in inks(m) for ink in cut)

    def far(ink, t, z=1.0):
        return PER_EM * (abs(ink[1] - z * t[1]) + abs(ink[2] - z * t[2])) + bin(ink[0] ^ t[0]).count("1")
    out = []
    for n, (char, font, _, q, comps) in enumerate(todo):
        kind = kind_of(char)
        if kind is None:
            continue
        here = inks(n)
        if not all(here):                            # no ink at one cut: a missing or invented character, counted elsewhere
            continue
        mine, at = min((far(ink, own(n)), ink[3]) for cut in here for ink in cut)
        z = design(font)
        best = min(((far(ink, t[1:], z), t[0], ink, t[4]) for cut in here for ink in cut for t in templates()[kind]
                    if not alike(char, t[0])), key=lambda b: b[0])
        b = best[2][3]
        rings = [c[4] for c in pages[-1][0] if b[0] - 3 <= c[0] and c[2] <= b[2] + 3 and b[1] - 3 <= c[1] and c[3] <= b[3] + 3]
        ring = bool(rings) and sum(rings) == best[3] != sum(c[4] for c in comps) and char != "s"
        near = [m for m, o in enumerate(todo) if m != n and not alike(o[0], char)
                and abs(o[3][0] - q[0]) <= NEAR * em and abs(o[3][1] - q[1]) <= NEAR * em]
        excused = best[0] <= max(FIT, SIGN_FIT) and any(far(best[2], own(m)) <= best[0] + NEAR_FIT and not settled(m, best[2][3])
                                         for m in near)
        out.append((char, best[1], at if mine <= best[0] else best[2][3], comps, mine, best[0], excused, ring))
    return out


def _fit(w: tuple) -> bool:
    return w[4] < SURE and w[4] <= w[5]


def fits(weighed: list) -> dict:
    """{id of a rendered component: the page box of its cell's ink} of the cells whose page ink is the character set: a bar a
    little off its cell was "invented", a small sigma whose ring the scan filled had "holes". Only
    where no other character fits that ink better: a c set for an e is near to it too"""
    return {id(c): w[2] for w in weighed if _fit(w) for c in w[3]}


#: a letter's ink may fit another character this much worse than FIT where the one set is WIDE_MARGIN further off: a bold or
#: broken letter stands 31 to 34 from every template and a B set on it 80 to 105. On right displays of ibm50c, d and f
#: (development) 2 of 13,442 characters meet it
WIDE_FIT, WIDE_MARGIN = 34, 50


def near_enough(w: tuple) -> bool:
    """whether the ink of a weighed cell fits the other character well enough to charge the one set"""
    if kind_of(w[0]) == "sign":
        return w[5] <= SIGN_FIT
    return w[5] <= FIT or w[5] <= WIDE_FIT and w[4] - w[5] >= WIDE_MARGIN


def findings(cells_: list) -> list:
    """[(the character set, the one the page's ink fits, the page box, its rendered components)] of one display's weigh"""
    out = [w[:4] for w in cells_ if (w[4] >= SURE or w[7]) and not w[6] and near_enough(w)
           and w[4] - w[5] >= (RING_MARGIN if w[7] else SIGN_MARGIN if kind_of(w[0]) == "sign" else MARGIN)]
    held = sum(map(_fit, cells_))
    return [] if len(out) > max(1.5, SHARE * len(cells_)) or held < HELD * len(cells_) - 1 else out
