"""Planted-error detection: does the judge see the errors it should?

Takes readings the judge found exact, plants one known error per exact line, judges the planted copy as the board
does (glyph route, peers), and reports per error kind whether the planted line now carries a finding. The other side
of "the judge is done": a clean row is worth what the judge would have seen in it.

    python3 tools/plant_errors.py --clean <run dir> --out <dir> [--seed N] <set dir> ...

<set dir>: a board set (one folder per page, with <page>.pdf, judge-<col>/judge.out and <col>.lines.json).
<run dir>: clean judge outputs, <run dir>/<set name>/<page>-<col>/judge.out, from the same judge (prof.py's layout:
the folder <set name>-<tag> is accepted too). Plants go into copies under --out; no reading file is touched.

Kinds (each line takes one, drawn by the seeded RNG among those that apply to it):
  swap-similar  l<->1, O<->0, rn->m, m->rn, e->c, I->l          swap-other  a letter for an unlike one
  script-drop   a _{..} or ^{..} removed                        script-move  _ <-> ^
  frac          \\frac <-> \\tfrac                                 sign  + -> -, or - -> +
  merge         two words of text joined (a space removed)      maths-space  \\, \\; \\quad removed
  face          a maths letter x -> \\mathrm{x}                    line-drop  a whole line emptied (own run)
  text-face     a word of text -> \\textbf{word} (\\textit{word} on a line that has \\textbf already)
  variant       in maths, \\phi <-> \\varphi or \\epsilon <-> \\varepsilon: one letter's two forms, which the text test
                takes as one (judge.TEXT_VARIANTS) and the ink must still tell apart
  spelling      a hyphen in text -> en dash (U+2013), or an en dash -> hyphen: two members of one judge.SPELLINGS
                class, which the alignment treats as one key; only the ink can tell them apart
Detected: the planted line has a finding (G with kind g or s, U, R, or N: not compiled) where the clean run had
none on it; for
line-drop, the page's unpaired page glyphs grow by at least half the dropped line's clean pairs.
"""
from __future__ import annotations

import argparse
import collections
import copy
import glob
import json
import os
import random
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from inkdrill import judge as J  # noqa: E402

PRIVATE = ("9027b2a8b957", "scan-20260723-1130", "scan_20260530_213608")   # the owner's private documents: never read
COMMAND = re.compile(r"\\[A-Za-z]+|\\.")
MATHS = re.compile(r"\\\(.*?\\\)|\\\[.*?\\\]|\$\$.*?\$\$|\$[^$]*\$", re.S)
SIMILAR = [("rn", "m"), ("l", "1"), ("1", "l"), ("O", "0"), ("0", "O"), ("e", "c"), ("I", "l"), ("m", "rn")]
UNLIKE = dict(zip("abcdeghknoprstuvxyz", "kxsamztbqcaywlnzbqo"))


def free(text: str, maths: bool | None = None) -> list:
    """the character positions of `text` outside LaTeX command names; maths=True: inside a maths span only,
    False: outside every maths span, None: anywhere"""
    cmd = set()
    for m in COMMAND.finditer(text):
        cmd.update(range(m.start(), m.end()))
    spans = [range(m.start(), m.end()) for m in MATHS.finditer(text)]
    inm = lambda k: any(k in r for r in spans)
    return [k for k in range(len(text)) if k not in cmd and (maths is None or inm(k) == maths)]


def plants(text: str, formula: bool) -> dict:
    """kind -> a function(rng) giving the planted text, for the kinds that apply to this line"""
    out = {}
    pos = free(text)
    hit = [(k, a, b) for a, b in SIMILAR for k in pos if text.startswith(a, k)]
    if hit:
        out["swap-similar"] = lambda r, hit=hit: (lambda k, a, b: text[:k] + b + text[k + len(a):])(*r.choice(hit))
    other = [k for k in pos if text[k] in UNLIKE]
    if other:
        out["swap-other"] = lambda r, o=other: (lambda k: text[:k] + UNLIKE[text[k]] + text[k + 1:])(r.choice(o))
    scripts = list(re.finditer(r"[_^](?:\{[^{}]*\}|[A-Za-z0-9])", text))
    if scripts:
        out["script-drop"] = lambda r, s=scripts: (lambda m: text[:m.start()] + text[m.end():])(r.choice(s))
        # a move that would set two scripts of one kind side by side is not LaTeX (x_{a}^{b} -> x^{a}^{b})
        movable = [m for m in scripts
                   if not re.match(r"[_^]", text[m.end():m.end() + 1]) and not re.search(r"[_^](?:\{[^{}]*\}|\w)$",
                                                                                      text[:m.start()])]
        if movable:
            out["script-move"] = lambda r, s=movable: (lambda m: text[:m.start()] + ("^" if m.group()[0] == "_" else "_")
                                                       + text[m.start() + 1:])(r.choice(s))
    fr = list(re.finditer(r"\\[td]?frac\b", text))
    if fr:
        out["frac"] = lambda r, f=fr: (lambda m: text[:m.start()] + ("\\frac" if m.group() != "\\frac" else "\\tfrac")
                                       + text[m.end():])(r.choice(f))
    mpos = set(free(text, True)) if formula else set()
    signs = [k for k in mpos if text[k] in "+-"]
    if signs:
        out["sign"] = lambda r, s=signs: (lambda k: text[:k] + ("-" if text[k] == "+" else "+") + text[k + 1:])(r.choice(s))
    letters = [k for k in mpos if text[k].isalpha() and text[k].isascii()
               and not (k > 0 and text[k - 1].isalpha()) and not (k + 1 < len(text) and text[k + 1].isalpha())]
    if letters:
        out["face"] = lambda r, s=letters: (lambda k: text[:k] + "\\mathrm{%s}" % text[k] + text[k + 1:])(r.choice(s))
    sp = list(re.finditer(r"\\[,;]|\\quad\b|\\qquad\b", text)) if formula else []
    if sp:
        out["maths-space"] = lambda r, s=sp: (lambda m: text[:m.start()] + text[m.end():])(r.choice(s))
    tpos = set(free(text, False))
    gaps = [m for m in re.finditer(r"(?<=[A-Za-z]{2}) (?=[A-Za-z]{2})", text) if m.start() in tpos]
    if gaps:
        out["merge"] = lambda r, g=gaps: (lambda m: text[:m.start()] + text[m.end():])(r.choice(g))
    # a reading that names the wrong face of a word: the judge sets a line in the page's own family, so the face
    # the reading writes is what must still be charged (coordinator, 2026-12-02, the own-family gate)
    # one letter's other form in maths: the text test folds them, the ink must not (coordinator, 2026-12-06)
    var = [m for m in re.finditer(r"\\(var)?(phi|epsilon)(?![A-Za-z])", text)
           if formula and any(x.start() <= m.start() < x.end() for x in MATHS.finditer(text))]
    if var:
        out["variant"] = lambda r, v=var: (lambda m: text[:m.start()] + ("\\" + m[2] if m[1] else "\\var" + m[2])
                                           + text[m.end():])(r.choice(v))
    # two spellings of one alignment key (judge.ALIGNED): the pairing joins them, so the ink must see the swap
    # (coordinator, 2026-12-02, the spelling-class alignment gate)
    dashes = [k for k in tpos if text[k] in "-\u2013" and not text[k - 1:k + 1] == "--" and text[k:k + 2] != "--"]
    if dashes:
        out["spelling"] = lambda r, d=dashes: (lambda k: text[:k] + ("\u2013" if text[k] == "-" else "-")
                                               + text[k + 1:])(r.choice(d))
    words = [m for m in re.finditer(r"(?<![\\A-Za-z{])[A-Za-z]{3,}(?![A-Za-z}])", text)
             if all(k in tpos for k in range(m.start(), m.end()))]
    wrap = "\\textit" if "\\textbf" in text else "\\textbf"
    if words and not ("\\textbf" in text and "\\textit" in text):
        out["text-face"] = lambda r, w=words: (lambda m: text[:m.start()] + "%s{%s}" % (wrap, m.group())
                                               + text[m.end():])(r.choice(w))
    return out


def judged(path: str) -> dict:
    """a judge.out: per line L<i> its pairs, findings and unpaired; the page's JUDGE1 counts"""
    t = open(path, errors="replace").read()
    per = collections.defaultdict(lambda: {"pairs": 0, "found": 0})
    for ln in t.splitlines():
        p = ln.split()
        if not p or p[0] not in ("G", "U", "R", "N") or not p[1].startswith("L"):
            continue
        i = int(p[1][1:])
        if p[0] == "G":
            per[i]["pairs"] += 1
            per[i]["found"] += p[-1] in ("g", "s")
        else:
            per[i]["found"] += 1
    m = re.search(r"^JUDGE1 (.*)$", t, re.M)
    x = m.group(1).split() if m else []
    res = {x[k]: float(x[k + 1]) for k in range(0, len(x) - 1, 2)}
    page = re.search(r"^# page (\d+)", t, re.M)
    return {"lines": per, "res": res, "page": int(page[1]) if page else None, "scan": "scan route" in t}


def clean_out(run: str, setdir: str, key: str) -> str | None:
    s = os.path.basename(setdir.rstrip("/"))
    for p in (os.path.join(run, s, key, "judge.out"), os.path.join(run + "-" + s, key, "judge.out"),
              os.path.join(os.path.dirname(run), s + "-" + os.path.basename(run), key, "judge.out")):
        if os.path.exists(p):
            return p
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("sets", nargs="+")
    ap.add_argument("--clean", required=True, help="clean judge outputs (see the module docstring)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=20261202)
    ap.add_argument("--limit", type=int, default=0, help="at most this many page-columns (0: all)")
    a = ap.parse_args(argv)
    rng = random.Random(a.seed)
    os.makedirs(a.out, exist_ok=True)
    jobs, drops, book = [], [], []                   # book: (set, key, line, kind, before, after)
    for setdir in a.sets:
        sname = os.path.basename(setdir.rstrip("/"))
        for d in sorted(glob.glob(os.path.join(setdir, "*/"))):
            d = d.rstrip("/")
            n = os.path.basename(d)
            if any(x in n for x in PRIVATE):
                continue
            cols = [c for c in ("mathpix", "ours", "gemma4", "hybrid") if os.path.exists(os.path.join(d, c + ".lines.json"))]
            for c in cols:
                key = n + "-" + c
                co = clean_out(a.clean, setdir, key)
                if not co:
                    continue
                cl = judged(co)
                if cl["scan"] or cl["page"] is None:
                    continue
                doc = json.load(open(os.path.join(d, c + ".lines.json")))
                pg = next((p for p in doc["pages"] if p.get("page") == cl["page"]), None) or doc["pages"][cl["page"] - 1]
                lv = J.leaves(pg)
                exact = [i for i, ln in enumerate(lv) if cl["lines"][i]["pairs"] and not cl["lines"][i]["found"]]
                if not exact:
                    continue
                planted = copy.deepcopy(doc)
                ppg = next((p for p in planted["pages"] if p.get("page") == cl["page"]), None) or \
                    planted["pages"][cl["page"] - 1]
                plv = J.leaves(ppg)
                for i in exact:
                    opts = plants(lv[i]["text"], J.is_formula(lv[i]))
                    if not opts:
                        continue
                    kind = rng.choice(sorted(opts))
                    new = opts[kind](rng)
                    if new == lv[i]["text"]:
                        continue
                    plv[i]["text"] = new
                    book.append((sname, key, i, kind, lv[i]["text"], new))
                peers = [os.path.join(d, x + ".lines.json") for x in cols if x != c]
                pdf = os.path.join(d, n + ".pdf")
                lj = os.path.join(a.out, "plant", sname, key + ".lines.json")
                os.makedirs(os.path.dirname(lj), exist_ok=True)
                json.dump(planted, open(lj, "w"))
                jobs.append((pdf, cl["page"], lj, os.path.join(a.out, "run", sname, key), peers))
                # line-drop in a run of its own: one exact line emptied
                i = rng.choice(exact)
                dropped = copy.deepcopy(doc)
                dpg = next((p for p in dropped["pages"] if p.get("page") == cl["page"]), None) or \
                    dropped["pages"][cl["page"] - 1]
                J.leaves(dpg)[i]["text"] = ""
                ljd = os.path.join(a.out, "plant", sname, key + ".drop.lines.json")
                json.dump(dropped, open(ljd, "w"))
                drops.append((sname, key, i, cl["lines"][i]["pairs"], cl["res"].get("a_unpaired", 0)))
                jobs.append((pdf, cl["page"], ljd, os.path.join(a.out, "run", sname, key + ".drop"), peers))
                if a.limit and len(jobs) >= 2 * a.limit:
                    break
            if a.limit and len(jobs) >= 2 * a.limit:
                break
    json.dump({"seed": a.seed, "plants": book, "drops": drops}, open(os.path.join(a.out, "plants.json"), "w"), indent=0)
    J.judge_batch(jobs, route="glyph", bwd=os.path.join(a.out, "batch"))
    for p in glob.glob(os.path.join(a.out, "**", "*.pgm"), recursive=True):
        os.remove(p)
    return report(a.out, book, drops)


def report(out: str, book: list, drops: list) -> int:
    hit, n = collections.Counter(), collections.Counter()
    misses = []
    for sname, key, i, kind, before, after in book:
        p = os.path.join(out, "run", sname, key, "judge.out")
        if not os.path.exists(p):
            continue
        got = judged(p)["lines"][i]
        n[(kind, sname)] += 1
        if got["found"]:
            hit[(kind, sname)] += 1
        else:
            misses.append((kind, sname, key, i, before, after))
    for sname, key, i, pairs, a0 in drops:
        p = os.path.join(out, "run", sname, key + ".drop", "judge.out")
        if not os.path.exists(p):
            continue
        a1 = judged(p)["res"].get("a_unpaired", 0)
        n[("line-drop", sname)] += 1
        if a1 - a0 >= max(1, pairs / 2):
            hit[("line-drop", sname)] += 1
        else:
            misses.append(("line-drop", sname, key, i, "%d pairs" % pairs, "a_unpaired %d -> %d" % (a0, a1)))
    lines = ["kind           set            detected / planted"]
    for kind in sorted({k for k, _ in n}):
        for sname in sorted({s for _, s in n}):
            if n[(kind, sname)]:
                lines.append("%-14s %-14s %4d / %-4d %5.1f %%" % (kind, sname, hit[(kind, sname)], n[(kind, sname)],
                                                              100 * hit[(kind, sname)] / n[(kind, sname)]))
    lines.append("misses:")
    lines += ["  %s %s %s L%d: %r -> %r" % m for m in misses]
    text = "\n".join(lines) + "\n"
    open(os.path.join(out, "report.txt"), "w").write(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
