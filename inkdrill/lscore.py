"""lscore.py -- layer L: where a reader put each maths formula's extent in its text, per formula.

Layer B asks whether a reader cut the glyphs it read as maths into the right units; this layer asks which glyphs
it read as maths at all. A formula partly written as words, two formulas in one \\( \\), a word pulled into a run:
each is an extent error, and each is invisible to a token edit distance over the whole line. No units are read,
so any reader with \\( \\) runs in its line text and math records can be scored.

G1  each truth glyph goes to the reader line whose region holds its ink centre (the smallest such region); a glyph
    in no region is NOT_REACHED
G2  per reader line (its truth glyphs in setting order, each formula's in its tree order), its tokens (text characters outside runs; a run's LaTeX leaves, fraction bars dropped, \\sin
    and its kin as letters; a math record's leaves, its \\tag as text "(n)") are aligned by edit distance with the
    line's truth keys (a text glyph's label letters, a maths glyph's unitscore.glyph_key, both normalised); a glyph
    is IN_MATH (with its span) if a letter of it aligned to a maths token, else IN_TEXT if to a text token, else
    UNALIGNED
G3  per formula: EXACT (every glyph in maths, one span per printed row, and no span of it holds another formula's
    glyph or a text glyph), SPLIT (two or more spans within one printed row), MERGED (a span of it holds another
    formula's glyph or a text glyph); exact implies neither
G4  per row: glyphs = in_math + in_text + unaligned + not_reached; formulas >= exact; text_in_math counts text
    glyphs IN_MATH, split as text_in_display (a math record) and text_in_inline (a run); recall = in_math / glyphs,
    precision = in_math / (in_math + that kind's text_in_math)
G5  box F for display formulas (ICDAR formula detection): truth boxes are display formulas' box_px, reader boxes
    its math records' regions; one-to-one, greedy by IoU; F at IoU 0.5 and 0.75
G6  truth_reading(truth): the truth's own text with its inline formulas as runs, each display formula one math
    record over its own box (its number a text line); scored against itself every formula is exact, recall and
    precision 100, box F 1
G7  the alignment gate: aligned / reached truth glyphs (a substitution is aligned), printed beside every row
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sys
import unicodedata

from . import latexmath as L
from . import rtscore as T
from . import unitscore as U
from .texmath import Unsupported

KINDS = ("display", "inline")
FIELDS = ("formulas", "exact", "split", "merged", "glyphs", "in_math", "in_text", "unaligned", "not_reached")
SET_FIELDS = ("text_glyphs", "text_in_math", "text_in_display", "text_in_inline", "text_in_text", "reached", "aligned", "spans", "unparsed_spans",
              "boxes_truth", "boxes_reader", "tp50", "tp75")
RATES = ("exact_rate", "split_rate", "merged_rate", "recall", "precision", "box_f50", "box_f75")
TAG = re.compile(r"\\tag\*?\s*\{([^{}]*)\}")
#: what readers write in text for a maths symbol, as its command (norm_label then applies)
CHAR = {"−": "-", "×": "\\times", "·": "\\cdot", "≤": "\\le", "≥": "\\ge", "≠": "\\ne", "±": "\\pm", "∓": "\\mp",
        "∈": "\\in", "∪": "\\cup", "∩": "\\cap", "→": "\\rightarrow", "←": "\\leftarrow", "∞": "\\infty", "≈": "\\approx",
        "∼": "\\sim", "≡": "\\equiv", "⊂": "\\subset", "⊃": "\\supset", "⊆": "\\subseteq", "⊇": "\\supseteq", "∗": "*",
        "∂": "\\partial", "∇": "\\nabla", "∀": "\\forall", "∃": "\\exists", "′": "\\prime", "∑": "\\sum", "∏": "\\prod",
        "∫": "\\int", "∘": "\\circ", "∧": "\\wedge", "∨": "\\vee", "⟨": "\\langle", "⟩": "\\rangle", "ℓ": "\\ell",
        # TeX's two forms of six Greek letters, as unicode-math maps them: the "symbol" code points are \\phi,
        # \\epsilon and the var forms of theta, pi, rho; the plain small letters phi and epsilon are \\varphi,
        # \\varepsilon, and the final sigma \\varsigma
        "ϕ": "\\phi", "φ": "\\varphi", "ϵ": "\\epsilon", "ε": "\\varepsilon", "ϑ": "\\vartheta", "ϖ": "\\varpi",
        "ϱ": "\\varrho", "ς": "\\varsigma"}
WORDS = set(L.LOGLIKE) | set(L.LIMLIKE)


def char_key(c):
    """G2: a text character's key: a maths symbol written as text maps to its command; Greek by its name"""
    if c in CHAR: return U.norm_label(CHAR[c])
    if not c.isascii():
        n = unicodedata.name(c, "")
        for case, pre in (("GREEK SMALL LETTER ", str.lower), ("GREEK CAPITAL LETTER ", str.capitalize)):
            if n.startswith(case): return U.norm_label("\\" + pre(n[len(case):].split()[0]))
    return c


def truth_keys(g):
    """G2: a glyph's keys: a text glyph's label letters (a ligature is several), a maths glyph its one key"""
    if g["mode"] != "math": return [char_key(c) for c in g["label"]] or [g["label"]]
    return [U.glyph_key(g)]


# ---------------------------------------------------------------- the reader's tokens (G2)

def _maths_tokens(src):
    """a maths source's keys in order; (keys, parsed)"""
    try: tree = T.reader_tree(src)
    except Unsupported:
        out = []                                                     # fallback: its symbol tokens
        try: ts = T._reader_tokens(src)
        except Unsupported: ts = []
        for t in ts:
            if t in ("{", "}", "^", "_", "&", "\\\\") or t in L.HANDLERS or t in L.MUSKIP: continue
            out += _expand(U.norm_label(t))
        return out, False
    out = []
    for n in T.leaves(tree, []):
        if n["kind"] != "FRAC": out += _expand(T.key(n))
    return out, True


def _expand(k):
    return list(k[1:]) if k.startswith("\\") and k[1:] in WORDS else [k]


def line_tokens(ln, li):
    """G2: [(key, span or None)] for one reader line, and (spans, unparsed spans); span = (line index, run)"""
    text = ln.get("text") or ""
    if ln.get("type") == "math":
        tags = TAG.findall(text)
        keys, ok = _maths_tokens(TAG.sub("", text))
        toks = [(k, (li, 0)) for k in keys] + [(char_key(c), None) for t in tags for c in "(" + t + ")" if not c.isspace()]
        return toks, 1, 0 if ok else 1
    toks, spans, bad, k, pos = [], 0, 0, 0, 0
    for m in T.RUN.finditer(text):
        toks += [(char_key(c), None) for c in text[pos:m.start()] if not c.isspace()]
        k += 1; spans += 1
        keys, ok = _maths_tokens(m.group(1))
        bad += not ok
        toks += [(x, (li, k)) for x in keys]
        pos = m.end()
    toks += [(char_key(c), None) for c in text[pos:] if not c.isspace()]
    return toks, spans, bad


def align(a, b):
    """G2: {index in a: index in b} for [(key, is maths)] lists: edit distance on the keys, ties broken toward
    pairs of one mode (an equation number's digit is not taken for the formula's), so a cost is (edits, mode
    mismatches) compared in that order; a cross-mode match of equal keys still beats deleting both"""
    n, m = len(a), len(b)
    D = [[(0, 0)] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1): D[i][0] = (i, 0)
    for j in range(m + 1): D[0][j] = (j, 0)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d = D[i - 1][j - 1]
            D[i][j] = min((D[i - 1][j][0] + 1, D[i - 1][j][1]), (D[i][j - 1][0] + 1, D[i][j - 1][1]),
                          (d[0] + (a[i - 1][0] != b[j - 1][0]), d[1] + (a[i - 1][1] != b[j - 1][1])))
    out, i, j = {}, n, m
    while i and j:
        d = D[i - 1][j - 1]
        if D[i][j] == (d[0] + (a[i - 1][0] != b[j - 1][0]), d[1] + (a[i - 1][1] != b[j - 1][1])):
            out[i - 1] = j - 1; i -= 1; j -= 1
        elif D[i][j] == (D[i - 1][j][0] + 1, D[i - 1][j][1]): i -= 1
        else: j -= 1
    return out


# ---------------------------------------------------------------- one page

def _regions(reading, dpi):
    """[(x0, y0, x1, y1) in page px, line, line index)] for every reader line with a region"""
    out = []
    for page in reading.get("pages", []):
        s = dpi / float((page.get("units_frame") or {}).get("px", {}).get("dpi", 400))
        for ln in page.get("lines", []):
            rg = ln.get("region")
            if not rg: continue
            box = (rg["top_left_x"] * s, rg["top_left_y"] * s, (rg["top_left_x"] + rg["width"]) * s,
                   (rg["top_left_y"] + rg["height"]) * s)
            out.append((box, ln, len(out)))
    return out


def _home(glyphs, regions):
    """G1: {glyph index: line index} by ink centre, the smallest region holding it"""
    order = sorted(regions, key=lambda r: r[0][1])
    out = {}
    for k, g in enumerate(glyphs):
        x0, y0, x1, y1 = g["ink_px"]
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        best = None
        for box, _, li in order:
            if box[1] > cy: break
            if box[0] <= cx <= box[2] and cy <= box[3]:
                a = (box[2] - box[0]) * (box[3] - box[1])
                if best is None or a < best[0]: best = (a, li)
        if best is not None: out[k] = best[1]
    return out


def score_page(truth, reading):
    """G1-G5: ({kind: Counter(FIELDS)} with "all", Counter(SET_FIELDS))"""
    G = truth["glyphs"]
    regions = _regions(reading, truth["page"]["dpi"]) if reading is not None else []
    home = _home(G, regions)
    by_line = collections.defaultdict(list)
    for k in sorted(home): by_line[home[k]].append(k)
    rank = canonical_rank(truth)
    status, st = {}, collections.Counter()                           # glyph -> ("math", span) | ("text",) | ...
    for box, ln, li in regions:
        toks, spans, bad = line_tokens(ln, li)
        st["spans"] += spans; st["unparsed_spans"] += bad
        ks = _reading_order(by_line.get(li, []), G, rank)
        flat = [(k, key) for k in ks for key in truth_keys(G[k])]
        amap = align([(key, G[k]["mode"] == "math") for k, key in flat], [(t, sp is not None) for t, sp in toks])
        for i, (k, _) in enumerate(flat):
            if i not in amap: continue
            sp = toks[amap[i]][1]
            cur = status.get(k)
            if sp is not None: status[k] = ("math", sp)
            elif cur is None: status[k] = ("text",)
    out = collections.defaultdict(collections.Counter)
    _formulas(truth, home, status, out)
    for k, g in enumerate(G):
        if k in home: st["reached"] += 1; st["aligned"] += k in status
        if g["mode"] == "math" or g.get("formula") is not None: continue
        st["text_glyphs"] += 1
        s = status.get(k, ("",))
        st["text_in_text"] += s[0] == "text"
        if s[0] == "math":                                           # a math record is run 0, a \( \) run k >= 1
            st["text_in_math"] += 1; st["text_in_display" if s[1][1] == 0 else "text_in_inline"] += 1
    st.update(_box_f(truth, regions))
    return out, st


def canonical_rank(truth):
    """G2: {glyph: its place in its formula's tree order} (rtscore.leaves: base sub sup, bar num den, base accent),
    the order a reader's LaTeX writes; TeX sets a limit above its operator first, an accent before its base"""
    out = {}
    for fm in truth["formulas"]:
        if not fm.get("mexpr"): continue
        i = 0
        for n in T.leaves(fm["mexpr"], []):
            for k in n.get("glyphs") or []: out[k] = i; i += 1
    return out


def _reading_order(ks, G, rank):
    """a line's glyphs in setting order, each formula's run of them in tree order where it first appears"""
    out, seen = [], set()
    for k in ks:
        f = G[k].get("formula")
        if f is None or k not in rank: out.append(k); continue
        if f in seen: continue
        seen.add(f)
        out += sorted((j for j in ks if G[j].get("formula") == f and j in rank), key=lambda j: rank[j])
    return out


def _formulas(truth, home, status, out):
    """G3: per formula, its glyphs' status and exact / split / merged"""
    G = truth["glyphs"]
    owners = collections.defaultdict(set)                            # span -> formulas and "text" in it
    for k, s in status.items():
        if s[0] == "math": owners[s[1]].add(G[k]["formula"] if G[k].get("formula") is not None else "text")
    for f, fm in enumerate(truth["formulas"]):
        ks = [k for k in fm.get("glyphs") or [] if G[k]["mode"] == "math"]
        if fm["kind"] not in KINDS or not ks: continue
        c = collections.Counter(formulas=1, glyphs=len(ks))
        rows = collections.defaultdict(set)
        for k in ks:
            s = status.get(k)
            if k not in home: c["not_reached"] += 1
            elif s is None: c["unaligned"] += 1
            elif s[0] == "text": c["in_text"] += 1
            else: c["in_math"] += 1; rows[G[k]["line"]].add(s[1])
        split = any(len(v) > 1 for v in rows.values())
        merged = any(owners[sp] - {f} for v in rows.values() for sp in v)
        c["split"], c["merged"] = int(split), int(merged)
        c["exact"] = int(c["in_math"] == len(ks) and not split and not merged)
        for key in (fm["kind"], "all"): out[key].update(c)


def _iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def _box_f(truth, regions):
    """G5: one-to-one greedy matching of display boxes to math record regions, by IoU"""
    tb = [fm["box_px"] for fm in truth["formulas"] if fm["kind"] == "display" and fm.get("box_px")]
    rb = [box for box, ln, _ in regions if ln.get("type") == "math"]
    pairs = sorted(((_iou(a, b), i, j) for i, a in enumerate(tb) for j, b in enumerate(rb)), reverse=True)
    used_t, used_r, out = set(), set(), collections.Counter(boxes_truth=len(tb), boxes_reader=len(rb))
    for v, i, j in pairs:
        if v < 0.5 or i in used_t or j in used_r: continue
        used_t.add(i); used_r.add(j)
        out["tp50"] += 1; out["tp75"] += v >= 0.75
    return out


# ---------------------------------------------------------------- the self-test (G6)

def truth_reading(truth):
    """G6: per truth line one reader line: a display row a math record (its formula's LaTeX, the number as \\tag),
    otherwise text with each inline formula as a run; regions are the lines' boxes at the page's dpi"""
    G, F = truth["glyphs"], truth["formulas"]
    lines, done = [], set()
    box = lambda b: {"top_left_x": b[0], "top_left_y": b[1], "width": b[2] - b[0], "height": b[3] - b[1]}
    for tl in truth.get("lines", []):
        ks = tl["glyphs"]
        region = box(tl["box_px"])
        disp = [G[k]["formula"] for k in ks if G[k].get("formula") is not None and F[G[k]["formula"]]["kind"] == "display"]
        if disp:                                       # one record per display formula, its own box (ICDAR's unit)
            f = disp[0]
            num = "".join(G[k]["label"] for k in ks if G[k].get("formula") is None).strip("()")
            if num: lines.append({"type": "text", "text": "(%s)" % num, "region": box(_union(
                [G[k]["ink_px"] for k in ks if G[k].get("formula") is None]))})
            if f not in done:
                done.add(f)
                lines.append({"type": "math", "text": "\\[ %s \\]" % F[f]["latex"], "region": box(F[f]["box_px"])})
            continue
        parts, cur = [], None
        for k in ks:
            f = G[k].get("formula")
            if f != cur and f is not None: parts.append(" \\(%s\\) " % F[f]["latex"])
            elif f is None: parts.append(G[k]["label"])
            cur = f
        lines.append({"type": "text", "text": "".join(parts), "region": region})
    return {"pages": [{"units_frame": {"px": {"dpi": truth["page"]["dpi"]}}, "lines": lines}]}


def _union(bs):
    return [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)]


# ---------------------------------------------------------------- rows and CLI

def rates(c, st, kind="all"):
    """G4, G5: exact, split and merged as shares of formulas (the headline, eqlists 2026-12-28), recall, precision
    (text glyphs in this kind's spans: a math record's for display, a run's for inline), box F at 0.5 and 0.75
    ("" where a denominator is 0)"""
    tim = st["text_in_math" if kind == "all" else "text_in_" + kind]
    pct = lambda a, b: "%.1f" % (100.0 * a / b) if b else ""
    def f1(tp):
        p, r = st["boxes_reader"], st["boxes_truth"]
        return "%.3f" % (2.0 * tp / (p + r)) if p + r else ""
    return [pct(c["exact"], c["formulas"]), pct(c["split"], c["formulas"]), pct(c["merged"], c["formulas"]),
            pct(c["in_math"], c["glyphs"]), pct(c["in_math"], c["in_math"] + tim), f1(st["tp50"]), f1(st["tp75"])]


def header():
    return ("page", "reader", "kind") + FIELDS + RATES + SET_FIELDS


def _emit(page, reader, sc, st):
    return [[page, reader, k] + [sc[k][f] for f in FIELDS] + rates(sc[k], st, k) +
            ([st[f] for f in SET_FIELDS] if k == "all" else [""] * len(SET_FIELDS))
            for k in ("all",) + KINDS if sc[k]["formulas"]]


def rows(setdir, rdir, reader, pages=None, self_test=False):
    """TSV rows: page, reader, kind, FIELDS, RATES, SET_FIELDS (on kind "all"); a set total as page ALL"""
    out, tot, stt = [], collections.defaultdict(collections.Counter), collections.Counter()
    for p in pages or sorted(d for d in os.listdir(setdir) if os.path.isfile(os.path.join(setdir, d, "truth.json"))):
        with open(os.path.join(setdir, p, "truth.json"), encoding="utf-8") as fh: truth = json.load(fh)
        if self_test: reading = truth_reading(truth)
        else:
            rp = U.find_reading(rdir, p)
            reading = None
            if rp and rp.endswith(".json"):
                with open(rp, encoding="utf-8") as fh: reading = json.load(fh)
        sc, st = score_page(truth, reading)
        for k, c in sc.items(): tot[k].update(c)
        stt.update(st)
        out += _emit(p if reading is not None else p + " (no reading)", reader, sc, st)
    return out + _emit("ALL", reader, tot, stt)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m inkdrill.lscore", description=__doc__.split("\n")[0])
    ap.add_argument("setdir", help="a synth set: <page>/truth.json")
    ap.add_argument("readings", nargs="?", help="a reader's output: <page>/**/<page>.lines.json")
    ap.add_argument("--reader", default="reader")
    ap.add_argument("--self-test", action="store_true", help="score the truth's own text (G6)")
    a = ap.parse_args(argv)
    if not a.self_test and not a.readings: ap.error("readings are required unless --self-test")
    print("\t".join(header()))
    for r in rows(a.setdir, a.readings, "truth" if a.self_test else a.reader, self_test=a.self_test):
        print("\t".join(str(x) for x in r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
