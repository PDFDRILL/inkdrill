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
G2  the owner pixels under a reader line's units pick the truth formula (most ink) and the printed rows it reads
    (>= ROW_SHARE of the line's owned ink); a row two lines read is scored once, by the line with more of its ink
G3  the truth leaves of those rows and the reader's leaves are aligned by edit distance on unitscore.norm_label;
    an aligned pair with different labels is a G error in place: its edges are scored here as for an equal pair
G4  a truth edge with both ends in the scored rows is RIGHT (the aligned reader ends carry an edge of that kind),
    WRONG_KIND (an edge of another kind), MISSING (none), UNALIGNED (an end has no reader leaf: B, G or L's);
    with its ends in two printed rows it is CROSS_ROW (layer L's) and not scored. A reader edge between aligned
    ends with no truth edge is EXTRA
G5  a reader display that does not parse keeps its rows' edges as MISSING_UNPARSED (never out of the denominator);
    display rows no reader line reads: NOT_REACHED. Per kind: truth = right + wrong_kind + missing +
    missing_unparsed + unaligned + not_reached + cross_row
G6  truth_reading(truth): the truth's own display LaTeX on lines whose units are its glyphs' boxes; scored
    against itself every scored edge is right (the self-test)
G8  every row carries reached, right_kind of reached (the headline) and of truth (eqlists 2026-12-28): not
    reached and cross row stay visible beside the rate that leaves them out
G9  --scope: display (math records; the default), inline (a text line's k-th \\( \\) run, from 1, with its symbols
    of "run" k, against the inline formulas) or all; the formulas and the reader items of the other scope are not read
G7  reader LaTeX: \\[ \\], \\tag, \\label, \\nonumber, \\displaystyle, \\left/\\right and size commands are dropped;
    an environment (aligned, multline, cases, array, ...) is synth's GRID of its rows' & cells, a cases' brace a
    \\{ leaf before it as synth builds it; \\overline is \\bar, other alphabets \\mathrm (SPELL); a symbol latexmath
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
DROP = re.compile(r"\\(?:tag\*?|label)\s*\{[^{}]*\}|\\(?:nonumber|notag|displaystyle|textstyle|right\.)")
SIZED = re.compile(r"\\(?:Bigg|bigg|Big|big)[lrm]?(?![A-Za-z])|\\(?:left|right)(?![A-Za-z])")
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

#: G7: what readers write for what latexmath knows: an overline is the bar accent, other alphabets are an alphabet
SPELL = {"\\overline": "\\bar", "\\mathbb": "\\mathrm", "\\mathcal": "\\mathrm", "\\mathsf": "\\mathrm",
         "\\mathfrak": "\\mathrm", "\\mathscr": "\\mathrm", "\\boldsymbol": "\\mathbf", "\\bm": "\\mathbf",
         "\\text": "\\mathrm", "\\textrm": "\\mathrm", "\\operatorname": "\\mathrm", "\\lbrace": "\\{",
         "\\rbrace": "\\}", "\\leqslant": "\\le", "\\geqslant": "\\ge"}
#: commands with arguments latexmath does not build: left refused (G5), never read as a symbol
ARGUED = {"\\sqrt", "\\stackrel", "\\overset", "\\underset", "\\underline", "\\overbrace", "\\underbrace",
          "\\binom", "\\dfrac", "\\tfrac", "\\widehat", "\\widetilde", "\\begin", "\\end"}
UNKNOWN = "?"           # a symbol latexmath lacks: a leaf no truth glyph is keyed by, so a G error in place


def _known(t):
    return (t in L.HANDLERS or t in L.MUSKIP or L.mathchar(t) is not None or t in ("{", "}")
            or (t.startswith("\\") and t[1:] in L.BIGOP) or t[1:] in L.LOGLIKE or t[1:] in L.LIMLIKE)


def _reader_tokens(src):
    """G7: the reader's tokens with SPELL applied and an unknown symbol as UNKNOWN; ARGUED stays (refused)"""
    out = []
    for t in L.tokens(src):
        t = SPELL.get(t, t)
        out.append(t if _known(t) or t in ARGUED or not (t.startswith("\\") or not t.isascii()) else UNKNOWN)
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
    S._kid(row, "item", _grid(body))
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
    """G2: (formula index, {row: owned px}) for the units of one reader item, over formulas of these kinds; (None,
    {}) when they hold no such maths"""
    G, ru = truth["glyphs"], truth["rules"]
    votes, rows = collections.Counter(), collections.defaultdict(collections.Counter)
    for b in boxes:
        for v, n in U.shares(b, w, h, own).items():
            el = G[v - 1] if v <= len(G) else ru[v - len(G) - 1]
            if el.get("formula") is None or truth["formulas"][el["formula"]]["kind"] not in kinds: continue
            votes[el["formula"]] += n; rows[el["formula"]][el["line"]] += n
    if not votes: return None, {}
    f = votes.most_common(1)[0][0]
    return f, rows[f]


SCOPES = {"display": ("display",), "inline": ("inline",), "all": ("display", "inline")}
RUN = re.compile(r"\\\((.*?)\\\)", re.S)


def _reader_items(reading, dpi, kinds):
    """G9: [(unit boxes in page px, LaTeX)]: a math record with units or symbols is one display item; a text line's
    k-th \\( \\) run is one inline item, with the symbols whose "run" is k, counted from 1 as gd3 24749bf writes it
    (set1: the least run is 1 on all 1772 text lines with symbols); runs with no symbols: no item"""
    out = []
    for page in reading.get("pages", []):
        s = dpi / float((page.get("units_frame") or {}).get("px", {}).get("dpi", 400))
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
    return out


def score_page(truth, owner, reading, conf=None, where=None, scope="display"):
    """G2-G5: {kind: Counter(FIELDS)} with "all", and Counter(STATS): reader lines, lines scored, unparsed, no
    maths under their units; truth leaves in the scored rows, aligned (G3), aligned with an equal label"""
    w, h, own = owner
    dpi = truth["page"]["dpi"]
    kinds = SCOPES[scope]
    lines = _reader_items(reading, dpi, kinds) if reading is not None else []
    assigned, per_line = {}, []                                      # (formula, row) -> (ink, line index)
    size = _row_ink(truth)
    for li, (boxes, _) in enumerate(lines):
        f, rows = _line_rows(boxes, truth, w, h, own, kinds)
        tot = sum(rows.values())
        keep = {r for r, n in rows.items() if n >= ROW_SHARE * tot or n >= 0.5 * size[f, r]}
        per_line.append((f, keep))
        for r in keep:
            if (f, r) not in assigned or rows[r] > assigned[f, r][0]: assigned[f, r] = (rows[r], li)
    out = collections.defaultdict(collections.Counter)
    stats = collections.Counter(lines=len(lines))
    tl = {f: leaves(fm["mexpr"], []) for f, fm in enumerate(truth["formulas"])
          if fm["kind"] in kinds and fm.get("mexpr")}
    te = {f: edges(truth["formulas"][f]["mexpr"], []) for f in tl}
    done = set()
    for li, (_, src) in enumerate(lines):
        f, keep = per_line[li]
        if f is None: stats["no_maths"] += 1; continue
        rows = {r for r in keep if assigned[f, r][1] == li}
        if not rows: continue
        done |= {(f, r) for r in rows}
        try: rt = reader_tree(src)
        except Unsupported: rt = None; stats["unparsed"] += 1
        stats["scored"] += 1
        loc = [] if where is not None else None
        stats.update(_score_rows(truth, tl[f], te[f], rows, rt, out, conf, loc))
        if loc: where += [(li, f, src, k, got) for k, got in loc]
    for f in tl:
        for a, b, k in te[f]:
            ra, rb = _leaf_row(a, truth), _leaf_row(b, truth)
            if ra != rb or ra is None: _add(out, k, "cross_row")
            elif (f, ra) not in done: _add(out, k, "not_reached")
    return out, stats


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


def _score_rows(truth, leaves_, edges_, rows, rt, out, conf, loc=None):
    """G3-G5 for the truth rows one reader line reads; rt None: the reader's source did not parse"""
    ti = [n for n in leaves_ if _leaf_row(n, truth) in rows]
    pos = {id(n): i for i, n in enumerate(ti)}
    rl = leaves(rt, []) if rt is not None else []
    rpos = {id(n): i for i, n in enumerate(rl)}
    amap = align([key(n) for n in ti], [key(n) for n in rl]) if rt is not None else {}
    redges = {}
    for a, b, k in (edges(rt, []) if rt is not None else []): redges[rpos[id(a)], rpos[id(b)]] = k
    tpairs = set()
    for a, b, k in edges_:
        ra, rb = _leaf_row(a, truth), _leaf_row(b, truth)
        if ra != rb or ra not in rows: continue                      # cross_row: counted once, by score_page
        i, j = pos[id(a)], pos[id(b)]
        tpairs.add((i, j))
        if rt is None: _add(out, k, "missing_unparsed"); continue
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
    tk, rk = [key(n) for n in ti], [key(n) for n in rl]
    return {"leaves": len(ti), "aligned": len(amap), "same": sum(tk[i] == rk[j] for i, j in amap.items())}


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
                                       "bbox": list(truth["glyphs"][k]["ink_px"])} for k in fm["glyphs"]]})
        if fm["kind"] != "display" or not fm.get("glyphs"): continue
        units = [{"box_pt": [v * s for v in truth["glyphs"][k]["ink_px"]], "cand": [[truth["glyphs"][k]["tex"], 1.0]]}
                 for k in fm["glyphs"]]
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


STATS = ("lines", "scored", "unparsed", "no_maths", "leaves", "aligned", "same")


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
