"""rtscore.py -- layer R/T: the relations of a reader's display LaTeX against a synth page's truth, per kind.

Layer B (unitscore) says whether a reader cut a display's glyphs into the right units, layer G whether it named
each unit right. This layer asks whether it put them in the right place: x^2 read as x_2 is a sub where the truth
has a sup. Both trees are synth's mexpr: the reader's LaTeX is parsed by latexmath and built into a tree by synth's
own builder (synth._list), the code that made the truth's, and one edge function reads both.

G1  edges(tree): (from, to, kind) over the tree's leaves in canonical order (SCRIPT base sub sup; FRAC bar num den;
    ACCENT base accent; GRID cells row by row). Kinds: right (a row's baseline neighbours, cells included: the
    tail of one item to the head of the next, so braces do not matter), sub, sup (a limit is the same LaTeX as a
    script and is scored as one), frac_num, frac_den, accent, row_below (a grid's rows). \\sqrt and matrices are
    not in latexmath nor synth: their kinds cannot occur and are not listed
G2  the owner pixels under a reader item's units pick the truth formula (most ink) and the printed rows it reads
    (>= ROW_SHARE of the item's owned ink, or half the row's); all items that read one formula are its fragments,
    scored together in reading order, less an item whose glyphs are all within another's (a second reading)
G3  each parsed fragment's leaves are aligned with the truth leaves under its own units' ink (tree order) by edit
    distance on unitscore.norm_label; a truth leaf under no fragment's ink (owning no pixel, or missed by every unit)
    goes with its tree-order neighbour's fragment, one under an unparsed fragment's ink with none;
    an aligned pair with different labels is a G error in place: its edges are scored here as for an equal pair
G4  a truth edge with both ends in the scored rows is RIGHT (the aligned reader ends carry an edge of that kind),
    WRONG_KIND (an edge of another kind), MISSING (none), UNALIGNED (an end has no reader leaf: B, G or L's);
    with its ends in two printed rows it is CROSS_ROW (layer L's) and not scored. A reader edge between aligned
    ends with no truth edge is EXTRA
G5  a reader fragment that does not parse keeps the edges at its ink as MISSING_UNPARSED (never out of the denominator);
    display rows no reader line reads: NOT_REACHED. Per kind: truth = right + wrong_kind + missing +
    missing_unparsed + unaligned + not_reached + cross_row
G6  truth_reading(truth): the truth's own display LaTeX on lines whose units are its glyphs' boxes; scored
    against itself every scored edge is right (the self-test)
G8  every row carries reached, right_kind of reached (the headline) and of truth (eqlists 2026-12-28): not
    reached and cross row stay visible beside the rate that leaves them out
G9  --scope: display (math records; the default), inline (a text line's k-th \\( \\) run, from 1, with its symbols
    of "run" k, against the inline formulas) or all; the formulas and the reader items of the other scope are not read
G7  reader LaTeX: \\[ \\], \\tag, \\label, \\nonumber, \\displaystyle, \\quad, \\qquad,
    \\left/\\right and size commands are dropped;
    an environment (aligned, multline, cases, array, ...) is synth's GRID of its rows' & cells, a cases' brace a
    \\{ leaf before it as synth builds it, a matrix's delimiters (pmatrix ( ), bmatrix [ ], ...) leaves either side
    as tools/synthfixture.py builds it; \\overline is \\bar, other alphabets \\mathrm (SPELL); a symbol latexmath
    lacks is a "?" leaf (a G error in place). A construct with arguments latexmath does not build (\\sqrt,
    \\stackrel: ARGUED) and anything else it refuses stays refused (G5)
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sys

from . import latexmath as L
from . import synth as S
from . import unitscore as U
from .texmath import Unsupported

KINDS = ("right", "sub", "sup", "frac_num", "frac_den", "accent", "row_below")
FIELDS = ("truth", "right_kind", "wrong_kind", "missing", "missing_unparsed", "unaligned", "not_reached",
          "cross_row", "extra")
ROW_SHARE = 0.10
DROP = re.compile(r"\\(?:tag\*?|label)\s*\{[^{}]*\}|\\(?:nonumber|notag|displaystyle|textstyle|right\.)"
                  r"|\\q?quad(?![A-Za-z])")      # spacing latexmath lacks (it sets \, \; \: \! itself)
SIZED = re.compile(r"\\(?:Bigg|bigg|Big|big)[lrm]?(?![A-Za-z])|\\(?:left|right)(?![A-Za-z])")
#: a matrix environment's delimiters, leaves either side of its GRID (synthfixture G4)
MATRIX = {"pmatrix": ("(", ")"), "bmatrix": ("[", "]"), "Bmatrix": ("\\{", "\\}"), "vmatrix": ("|", "|"),
          "Vmatrix": ("\\|", "\\|")}
ENV = re.compile(r"\\begin\{([a-zA-Z*]+)\}(?:\{[^{}]*\})?|\\end\{[a-zA-Z*]+\}")


# ---------------------------------------------------------------- trees and edges (G1)

ORDER = {"SCRIPT": ("base", "sub", "sup"), "FRAC": ("num", "den"), "ACCENT": ("base", "accent")}


def leaves(n, out):
    """G1: the tree's leaves in canonical order, each as its node; a FRAC's bar is the FRAC node itself"""
    if n is None: return out
    if n["kind"] == "SYM": out.append(n); return out
    if n["kind"] == "FRAC": out.append(n)
    order = ORDER.get(n["kind"])
    kids = sorted(n["kids"], key=lambda c: order.index(c["role"])) if order else n["kids"]
    for c in kids: leaves(c["node"], out)
    return out


def _head(n):
    """the leaf a node hangs from: a SYM, a FRAC's bar, a SCRIPT's or ACCENT's base, a ROW's first item"""
    if n is None or n["kind"] in ("SYM", "FRAC"): return n
    if n["kind"] == "GRID": return _head(next((c["node"] for c in n["kids"] if c["role"] == "cell"), None))
    return _head(n["kids"][0]["node"]) if n["kids"] else None


def _tail(n):
    """the leaf a node's right neighbour follows: a ROW's last item's tail, else its head"""
    if n is not None and n["kind"] == "ROW": return _tail(n["kids"][-1]["node"]) if n["kids"] else None
    return _head(n)


def edges(n, out):
    """G1: [(from node, to node, kind)]"""
    kids = n["kids"]
    pairs = []
    if n["kind"] == "ROW":
        pairs = [(_tail(a["node"]), _head(b["node"]), "right") for a, b in zip(kids, kids[1:])]
    elif n["kind"] == "SCRIPT":
        base = _head(kids[0]["node"]) if kids and kids[0]["role"] == "base" else None
        pairs = [(base, _head(c["node"]), c["role"]) for c in kids if c["role"] != "base"]
    elif n["kind"] == "FRAC":
        pairs = [(n, _head(c["node"]), "frac_" + c["role"]) for c in kids]
    elif n["kind"] == "ACCENT" and len(kids) == 2:
        pairs = [(_head(kids[0]["node"]), _head(kids[1]["node"]), "accent")]
    elif n["kind"] == "GRID":
        rows, cur = [], []
        for c in kids:
            if c["role"] == "rowend": rows.append(cur); cur = []
            else: cur.append(c["node"])
        pairs = [(_tail(a), _head(b), "right") for row in rows for a, b in zip(row, row[1:])]
        firsts = [_head(row[0]) for row in rows if row]
        pairs += [(a, b, "row_below") for a, b in zip(firsts, firsts[1:])]
    out += [(a, b, k) for a, b, k in pairs if a is not None and b is not None]
    for c in kids: edges(c["node"], out)
    return out


def key(n):
    return "-" if n["kind"] == "FRAC" else U.norm_label(n["label"])


# ---------------------------------------------------------------- the reader's LaTeX (G7)

UNKNOWN = "?"           # a symbol latexmath lacks: a leaf no truth glyph is keyed by, so a G error in place
#: G7: what readers write for what latexmath knows: an overline is the bar accent, other alphabets are an alphabet
SPELL = {"\\overline": "\\bar", "\\mathbb": "\\mathrm", "\\mathcal": "\\mathrm", "\\mathsf": "\\mathrm",
         "\\mathfrak": "\\mathrm", "\\mathscr": "\\mathrm", "\\boldsymbol": "\\mathbf", "\\bm": "\\mathbf",
         "\\text": "\\mathrm", "\\textrm": "\\mathrm", "\\operatorname": "\\mathrm", "\\lbrace": "\\{",
         "\\rbrace": "\\}", "\\leqslant": "\\le", "\\geqslant": "\\ge", "\\widetilde": "\\tilde", "\\widehat": "\\hat",
         "\\sqrt": UNKNOWN,          # a radical (no synth glyph is one): a "?" leaf, its argument a group after it
         "\\tfrac": "\\frac", "\\dfrac": "\\frac"}   # a style, not a relation (the stream route: 296 of 1,955 records)
#: commands with arguments latexmath does not build: left refused (G5), never read as a symbol
ARGUED = {"\\underline", "\\overbrace", "\\underbrace", "\\binom", "\\begin", "\\end"}
#: \\stackrel{a}{b} and \\overset{a}{b} are b with a above, \\underset{a}{b} b with a below: as {b}^{a}, {b}_{a}
STACKED = {"\\stackrel": "^", "\\overset": "^", "\\underset": "_"}


def _known(t):
    return (t in L.HANDLERS or t in L.MUSKIP or L.mathchar(t) is not None or t in ("{", "}")
            or (t.startswith("\\") and t[1:] in L.BIGOP) or t[1:] in L.LOGLIKE or t[1:] in L.LIMLIKE)


def _reader_tokens(src):
    """G7: the reader's tokens with SPELL applied and an unknown symbol as UNKNOWN; ARGUED stays (refused)"""
    ts, out, k = L.tokens(src), [], 0
    while k < len(ts):
        t = SPELL.get(ts[k], ts[k])
        if t in STACKED:
            a, k = L.group(ts, k + 1)
            b, k = L.group(ts, k)
            out += ["{"] + b + ["}", STACKED[t], "{"] + a + ["}"]
            continue
        out.append(t if _known(t) or t in ARGUED or not (t.startswith("\\") or not t.isascii()) else UNKNOWN)
        k += 1
    return out


def _cells(src):
    """a row's source: one node, or None when it sets nothing"""
    return S._list(L.parse(_reader_tokens(src)), S.Reg(), 0, True) if src.strip() else None


def _grid(body):
    g = S._node("GRID")
    for row in body.split("\\\\"):
        if not row.strip(): continue
        for cell in row.split("&"):
            n = _cells(cell)
            if n is not None: S._kid(g, "cell", n)
        S._kid(g, "rowend", S._node("ROW"))
    return g


def reader_tree(src):
    """G7: the mexpr of a reader's display source; raises Unsupported for what latexmath refuses"""
    s = src.strip()
    if s.startswith("\\["): s = s[2:]
    if s.endswith("\\]"): s = s[:-2]
    if s.startswith("$$") and s.endswith("$$"): s = s[2:-2]
    s = SIZED.sub("", DROP.sub("", s))
    m = ENV.search(s)
    if not m: return _cells(s.replace("&", "")) if "\\\\" not in s else _grid(s)
    pre, ends = s[:m.start()], [e for e in ENV.finditer(s)]
    last = ends[-1]
    if not last.group(0).startswith("\\end"): raise Unsupported("environment not closed")
    body, post = s[m.end():last.start()], s[last.end():]
    if ENV.search(body): raise Unsupported("nested environment")
    row, pre = S._node("ROW"), pre.replace("&", "").rstrip()
    brace = m.group(1) == "cases" or pre.endswith(("\\{", "\\lbrace"))
    for b in ("\\{", "\\lbrace"):
        if pre.endswith(b): pre = pre[:-len(b)]
    n = _cells(pre)
    if n is not None:
        for c in (n["kids"] if n["kind"] == "ROW" else [{"node": n}]): S._kid(row, "item", c["node"])
    if brace:
        S._kid(row, "item", S._node("SYM", "\\{", "\\left"))                 # synth's cases: the brace, then the GRID
    dl = MATRIX.get(m.group(1))
    if dl: S._kid(row, "item", S._node("SYM", dl[0], "\\left"))
    S._kid(row, "item", _grid(body))
    if dl: S._kid(row, "item", S._node("SYM", dl[1], "\\right"))
    n = _cells(post)
    if n is not None: S._kid(row, "item", n)
    return row["kids"][0]["node"] if len(row["kids"]) == 1 else row


# ---------------------------------------------------------------- alignment (G3)

def align(a, b):
    """G3: {index in a: index in b} by edit distance (substitution 1, unless equal); O(len a * len b)"""
    n, m = len(a), len(b)
    D = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1): D[i][0] = i
    for j in range(m + 1): D[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            D[i][j] = min(D[i - 1][j] + 1, D[i][j - 1] + 1, D[i - 1][j - 1] + (a[i - 1] != b[j - 1]))
    out, i, j = {}, n, m
    while i and j:
        if D[i][j] == D[i - 1][j - 1] + (a[i - 1] != b[j - 1]): out[i - 1] = j - 1; i -= 1; j -= 1
        elif D[i][j] == D[i - 1][j] + 1: i -= 1
        else: j -= 1
    return out


# ---------------------------------------------------------------- one page (G2, G4, G5)

def _leaf_row(n, truth):
    """a truth leaf's printed row: its first glyph's line, a bar's rule's line; None when inkless"""
    if n["kind"] == "FRAC": return truth["rules"][n["rule"]]["line"] if n.get("rule") is not None else None
    return truth["glyphs"][n["glyphs"][0]]["line"] if n.get("glyphs") else None


def _line_rows(boxes, truth, w, h, own, kinds=("display",)):
    """G2: (formula index, {row: owned px}, {owner values of that formula}) for the units of one reader item, over
    formulas of these kinds; (None, {}, set()) when they hold no such maths"""
    G, ru = truth["glyphs"], truth["rules"]
    votes, rows, vals = collections.Counter(), collections.defaultdict(collections.Counter), collections.defaultdict(set)
    for b in boxes:
        for v, n in U.shares(b, w, h, own).items():
            el = G[v - 1] if v <= len(G) else ru[v - len(G) - 1]
            if el.get("formula") is None or truth["formulas"][el["formula"]]["kind"] not in kinds: continue
            votes[el["formula"]] += n; rows[el["formula"]][el["line"]] += n; vals[el["formula"]].add(v)
    if not votes: return None, {}, set()
    f = votes.most_common(1)[0][0]
    return f, rows[f], vals[f]


SCOPES = {"display": ("display",), "inline": ("inline",), "all": ("display", "inline")}
RUN = re.compile(r"\\\((.*?)\\\)", re.S)


def region_dpi(page) -> float:
    """the dpi of a reading page's px regions: units_frame's (pdfreader's scan route, 400), else px_per_pt * 72
    (the stream route writes no units_frame: 3.472222 = 250 dpi), else 400 (gd3's lines.json)"""
    fr = (page.get("units_frame") or {}).get("px", {}).get("dpi")
    if fr: return float(fr)
    if page.get("px_per_pt"): return round(page["px_per_pt"] * 72, 2)
    return 400.0


def _reader_items(reading, dpi, kinds):
    """G9: [(unit boxes in page px, LaTeX)]: a math record with units or symbols is one display item; a text line's
    k-th \\( \\) run is one inline item, with the symbols whose "run" is k, counted from 1 as gd3 24749bf writes it
    (set1: the least run is 1 on all 1772 text lines with symbols); runs with no symbols: no item. A math record
    with neither (pdfreader's stream route) is one item whose one unit is its region"""
    out = []
    for page in reading.get("pages", []):
        s = dpi / region_dpi(page)
        for ln in page.get("lines", []):
            text = ln.get("text") or ""
            if ln.get("type") == "text":
                if "inline" not in kinds or not ln.get("symbols"): continue
                by = collections.defaultdict(list)
                for u in ln["symbols"]: by[u.get("run")].append(tuple(v * s for v in u["bbox"]))
                out += [(by[k], src) for k, src in enumerate(RUN.findall(text), 1) if by.get(k)]   # run 1 = the first
            elif "display" in kinds and (ln.get("units") or ln.get("symbols")):
                if ln.get("units"): boxes = [tuple(v * dpi / 72.0 for v in u["box_pt"]) for u in ln["units"]]
                else: boxes = [tuple(v * s for v in u["bbox"]) for u in ln["symbols"]]
                out.append((boxes, text))
            elif "display" in kinds and ln.get("type") == "math" and ln.get("region"):
                rg = ln["region"]                       # the stream route: no units, the region is the one unit
                x, y = rg["top_left_x"] * s, rg["top_left_y"] * s
                out.append(([(x, y, x + rg["width"] * s, y + rg["height"] * s)], text))
    return out


def score_page(truth, owner, reading, conf=None, where=None, scope="display"):
    """G2-G5: {kind: Counter(FIELDS)} with "all", and Counter(STATS): reader items, items scored, unparsed, no
    maths under their units; truth leaves in the scored rows, aligned (G3), aligned with an equal label; inked: of
    those, under a parsed fragment's own units, and how many of them aligned (the gate: the alignment's own rate,
    apart from what the reader left out of its runs)"""
    w, h, own = owner
    kinds = SCOPES[scope]
    lines = _reader_items(reading, truth["page"]["dpi"], kinds) if reading is not None else []
    size, groups = _row_ink(truth), collections.defaultdict(list)
    stats = collections.Counter(lines=len(lines))
    for li, (boxes, src) in enumerate(lines):
        f, rows, vals = _line_rows(boxes, truth, w, h, own, kinds)
        if f is None: stats["no_maths"] += 1; continue
        tot = sum(rows.values())
        keep = {r for r, n in rows.items() if n >= ROW_SHARE * tot or n >= 0.5 * size[f, r]}
        if keep: groups[f].append((li, keep, vals, src))
    out = collections.defaultdict(collections.Counter)
    tl = {f: leaves(fm["mexpr"], []) for f, fm in enumerate(truth["formulas"])
          if fm["kind"] in kinds and fm.get("mexpr")}
    te = {f: edges(truth["formulas"][f]["mexpr"], []) for f in tl}
    done = set()
    for f, items in groups.items():
        items = _fragments(items)
        rows = set().union(*(it[1] for it in items))
        done |= {(f, r) for r in rows}
        frags = []
        for li, _, vals, src in items:
            try: frags.append((reader_tree(src), vals))
            except Unsupported: frags.append((None, vals)); stats["unparsed"] += 1
        stats["scored"] += len(items)
        loc = [] if where is not None else None
        stats.update(_score_rows(truth, tl[f], te[f], rows, frags, out, conf, loc))
        if loc: where += [(items[0][0], f, " | ".join(it[3] for it in items), k, got) for k, got in loc]
    for f in tl:
        for a, b, k in te[f]:
            ra, rb = _leaf_row(a, truth), _leaf_row(b, truth)
            if ra != rb or ra is None: _add(out, k, "cross_row")
            elif (f, ra) not in done: _add(out, k, "not_reached")
    return out, stats


def _fragments(items):
    """G2: the reader items that read one formula, in reading order, less any whose ink is within another's (a
    second reading of the same glyphs; of two equal, the first stays)"""
    keep = []
    for i, it in enumerate(items):
        if not any(j != i and it[2] <= o[2] and (it[2] != o[2] or j < i) for j, o in enumerate(items)): keep.append(it)
    return keep


def _row_ink(truth):
    """G2: {(formula, row): ink px} from the truth's glyph counts and rule boxes"""
    out = collections.Counter()
    for g in truth["glyphs"]:
        if g.get("formula") is not None: out[g["formula"], g["line"]] += g.get("ink_px_count") or 1
    for r in truth["rules"]:
        if r.get("formula") is not None:
            x0, y0, x1, y1 = r["box_px"]; out[r["formula"], r["line"]] += max(1, (x1 - x0) * (y1 - y0))
    return out


def _add(out, k, field):
    """one edge of kind k into field, on its kind's row and on "all"; an extra edge is not a truth edge"""
    for c in (out[k], out["all"]):
        if field != "extra": c["truth"] += 1
        c[field] += 1


def _value(n, truth):
    """a truth leaf's owner value: glyph k -> k + 1, a bar's rule r -> G + 1 + r"""
    if n["kind"] == "FRAC": return len(truth["glyphs"]) + 1 + n["rule"] if n.get("rule") is not None else None
    return n["glyphs"][0] + 1 if n.get("glyphs") else None


def _score_rows(truth, leaves_, edges_, rows, frags, out, conf, loc=None):
    """G3-G5 for the truth rows the reader fragments of one formula read. frags: [(tree or None when its source did
    not parse, owner values under its units)]; parsed trees are concatenated for the alignment, each keeping its own
    edges (no edge between two fragments: their split is L's); an edge with an end under an unparsed fragment's ink,
    or any edge when nothing parsed, is missing_unparsed"""
    ti = [n for n in leaves_ if _leaf_row(n, truth) in rows]
    pos = {id(n): i for i, n in enumerate(ti)}
    bad = set().union(*[v for rt, v in frags if rt is None])
    owner = {}                                                       # owner value -> the first parsed fragment on it
    for j, (rt, v) in enumerate(frags):
        if rt is not None:
            for x in v: owner.setdefault(x, j)
    rl, redges, amap = [], {}, {}
    tk = [key(n) for n in ti]
    home, last = [], None                  # each truth leaf's fragment: by its ink; a leaf under no fragment's ink
    for n in ti:                           # (owning no pixel, or missed by every unit) follows its neighbour in order
        v = _value(n, truth)
        j = owner.get(v)
        if j is None and v not in bad: j = last
        home.append(j)
        if j is not None: last = j
    first = next((j for j in home if j is not None), None)
    home = [first if j is None and _value(n, truth) not in bad else j for j, n in zip(home, ti)]
    for j, (rt, _) in enumerate(frags):
        if rt is None: continue
        ls, base = leaves(rt, []), len(rl)
        rpos = {id(n): base + i for i, n in enumerate(ls)}
        rl += ls
        for a, b, k in edges(rt, []): redges[rpos[id(a)], rpos[id(b)]] = k
        mine = [i for i in range(len(ti)) if home[i] == j]                  # G3: its own ink, in tree order
        local = align([tk[i] for i in mine], [key(n) for n in ls])
        amap.update({mine[u]: base + v for u, v in local.items()})
    tpairs = set()
    for a, b, k in edges_:
        ra, rb = _leaf_row(a, truth), _leaf_row(b, truth)
        if ra != rb or ra not in rows: continue                      # cross_row: counted once, by score_page
        i, j = pos[id(a)], pos[id(b)]
        tpairs.add((i, j))
        if not rl or _value(a, truth) in bad or _value(b, truth) in bad: _add(out, k, "missing_unparsed"); continue
        if i not in amap or j not in amap: _add(out, k, "unaligned"); continue
        got = redges.get((amap[i], amap[j]))
        field = "right_kind" if got == k else "wrong_kind" if got is not None else "missing"
        if field == "wrong_kind":
            if conf is not None: conf[(k, got)] += 1
            if loc is not None: loc.append((k, got))
        _add(out, k, field)
    back = {v: u for u, v in amap.items()}
    for (x, y), k in redges.items():                                 # between two printed rows: layer L's
        if x in back and y in back and (back[x], back[y]) not in tpairs and \
                _leaf_row(ti[back[x]], truth) == _leaf_row(ti[back[y]], truth):
            _add(out, k, "extra")
    rk = [key(n) for n in rl]
    inked = [i for i, n in enumerate(ti) if _value(n, truth) in owner]   # under a parsed fragment's own units
    return {"leaves": len(ti), "aligned": len(amap), "same": sum(tk[i] == rk[j] for i, j in amap.items()),
            "inked": len(inked), "inked_aligned": sum(i in amap for i in inked)}


# ---------------------------------------------------------------- the self-test (G6)

def truth_reading(truth):
    """G6: a reading that is the truth: per display formula one math line, its LaTeX, a unit per glyph (box_pt);
    per inline formula one text line holding it as run 1, a symbol per glyph (bbox at the page's dpi)"""
    s = 72.0 / truth["page"]["dpi"]
    lines = []
    for f, fm in enumerate(truth["formulas"]):
        if fm["kind"] == "inline" and fm.get("glyphs"):
            lines.append({"type": "text", "text": "t \\( %s \\) t" % fm["latex"],
                          "symbols": [{"c": truth["glyphs"][k]["tex"], "p": 1.0, "run": 1,
                                       "bbox": list(truth["glyphs"][k]["ink_px"])} for k in fm["glyphs"]]
                          + [{"c": "-", "p": 1.0, "run": 1, "bbox": list(r["box_px"])}
                             for r in truth["rules"] if r.get("formula") == f]})
        if fm["kind"] != "display" or not fm.get("glyphs"): continue
        units = [{"box_pt": [v * s for v in truth["glyphs"][k]["ink_px"]], "cand": [[truth["glyphs"][k]["tex"], 1.0]]}
                 for k in fm["glyphs"]]
        units += [{"box_pt": [v * s for v in r["box_px"]], "cand": [["-", 1.0]]}           # a bar is a unit too
                  for r in truth["rules"] if r.get("formula") == f]
        x0, y0, x1, y1 = fm["box_px"]
        lines.append({"type": "math", "text": "\\[ %s \\]" % fm["latex"], "units": units,
                      "region": {"top_left_x": x0, "top_left_y": y0, "width": x1 - x0, "height": y1 - y0}})
    return {"pages": [{"units_frame": {"px": {"dpi": truth["page"]["dpi"]}}, "lines": lines}]}


# ---------------------------------------------------------------- set and CLI

def rows(setdir, rdir, reader, pages=None, conf=None, self_test=False, where=None, scope="display"):
    """TSV rows: page, reader, kind, FIELDS; a set total as page ALL, with lines/scored/unparsed on kind "all\""""
    out, tot, st = [], collections.defaultdict(collections.Counter), collections.Counter()
    for p in pages or sorted(d for d in os.listdir(setdir) if os.path.isfile(os.path.join(setdir, d, "truth.json"))):
        with open(os.path.join(setdir, p, "truth.json"), encoding="utf-8") as fh: truth = json.load(fh)
        if self_test: reading = truth_reading(truth)
        else:
            rp = U.find_reading(rdir, p)
            reading = None
            if rp and rp.endswith(".json"):
                with open(rp, encoding="utf-8") as fh: reading = json.load(fh)
        w = [] if where is not None else None
        sc, s = score_page(truth, U.read_owner(os.path.join(setdir, p, "owner.pgm")), reading, conf, w, scope)
        if w: where += [(p,) + x for x in w]
        for k, c in sc.items(): tot[k].update(c)
        st.update(s)
        out += _emit(p, reader, sc, s)
    return out + _emit("ALL", reader, tot, st)


STATS = ("lines", "scored", "unparsed", "no_maths", "leaves", "aligned", "same", "inked", "inked_aligned")


RATES = ("reached", "right_of_reached", "right_of_truth")


def header():
    return ("page", "reader", "kind") + FIELDS + RATES + STATS


def rates(c):
    """G8: reached = truth - not_reached - cross_row; right_kind as a percentage of reached (layer R's own rate)
    and of all truth (what was missed stays visible); "" where the denominator is 0"""
    reached = c["truth"] - c["not_reached"] - c["cross_row"]
    pct = lambda d: "%.1f" % (100.0 * c["right_kind"] / d) if d else ""
    return [reached, pct(reached), pct(c["truth"])]


def _emit(page, reader, sc, st):
    return [[page, reader, k] + [sc[k][f] for f in FIELDS] + rates(sc[k]) + ([st[f] for f in STATS] if k == "all"
            else [""] * len(STATS)) for k in ("all",) + KINDS if sc[k]["truth"] or sc[k]["extra"]]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m inkdrill.rtscore", description=__doc__.split("\n")[0])
    ap.add_argument("setdir", help="a synth set: <page>/truth.json and owner.pgm")
    ap.add_argument("readings", nargs="?", help="a reader's output: <page>/**/<page>.lines.json")
    ap.add_argument("--reader", default="reader")
    ap.add_argument("--scope", choices=sorted(SCOPES), default="display",
                    help="display (math records, default), inline (text lines' \\( \\) runs) or all (G9)")
    ap.add_argument("--self-test", action="store_true", help="score the truth's own LaTeX (G6): all right")
    ap.add_argument("--confusions", help="write (truth kind, reader kind, count) for wrong kinds here")
    ap.add_argument("--displays", help="write each wrong kind per display here: page, line (the reading's n-th "
                    "line with units, from 0), formula, truth kind, reader kind, count, the reader's LaTeX")
    a = ap.parse_args(argv)
    if not a.self_test and not a.readings: ap.error("readings are required unless --self-test")
    conf, where = collections.Counter(), []
    print("\t".join(header()))
    for r in rows(a.setdir, a.readings, "truth" if a.self_test else a.reader, conf=conf, self_test=a.self_test,
                  where=where, scope=a.scope):
        print("\t".join(str(x) for x in r))
    if a.displays:
        per = collections.Counter((p, li, f, " ".join(txt.split()), k, g) for p, li, f, txt, k, g in where)
        with open(a.displays, "w", encoding="utf-8") as fh:
            fh.write("page\tline\tformula\ttruth\treader\tcount\tlatex\n")
            for (p, li, f, txt, k, g), n in sorted(per.items()):
                fh.write("%s\t%d\t%d\t%s\t%s\t%d\t%s\n" % (p, li, f, k, g, n, txt))
    if a.confusions:
        with open(a.confusions, "w", encoding="utf-8") as fh:
            fh.write("truth\treader\tcount\n")
            for (k, g), n in sorted(conf.items(), key=lambda x: (-x[1], x[0])): fh.write("%s\t%s\t%d\n" % (k, g, n))
    return 0


if __name__ == "__main__":
    sys.exit(main())
