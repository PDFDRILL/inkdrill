"""Which FONT_UNMAPPED pages (OK_STANDIN since 2026-12-11: set in a stand-in family) the judge sets in their own font programs: measured per page, all its columns.

    python3 tools/admit_unmapped.py --runs <gate dir> --sets <set dir> ... --work <dir> [--out <list>]

<gate dir>: a gate's judge outputs as the gate runner writes them (<dir>/<set name>/<page>-<column>/judge.out, or the
folders <set name>-<tag> beside it: --runs prof/msz means prof/<set>-msz), from the judge as it is: its
FONT_UNMAPPED pages are the candidates, and its mapped page-columns are the reference. <set dir>: a board set.
Writes inkdrill/unmapped_admitted.json, which the judge reads (judge.admitted); the owner's private documents are
never read.

A page is admitted when, in EVERY column (coordinator, 2026-12-06: a board row compares columns judged alike):
  1. it can see errors: the planted kinds face, text-face and swap (tools/plant_errors.py) are each detected at
     >= PLANT_MIN where planted, over at least PLANT_FLOOR plants of those kinds;
  2. it makes no more false findings than a mapped page: its glyph-finding rate on text-agreeing lines (every pair one
     character on both sides, nothing unpaired) is at most the RATE_PCTL percentile of the mapped page-columns';
  3. its residual is not the judge's: page glyphs unpaired in EVERY column of the page are at most SHARED_MAX of its
     glyphs (held-out lib:23273a9ca353 p1 passed 1 and 2, and its 198 unpaired page glyphs were the same in both
     columns: two affiliation lines both readings had right and the rendering did not draw).
The list keeps every number beside the decision; `decide` reproduces the decision from them (tests).
"""
from __future__ import annotations

import argparse
import collections
import glob
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from inkdrill import judge as J  # noqa: E402

PRIVATE = ("9027b2a8b957", "scan-20260723-1130", "scan_20260530_213608")   # the owner's private documents: never read
COLUMNS = ("mathpix", "ours", "gemma4", "hybrid")
PLANT_KINDS = ("face", "text-face", "swap")
PLANT_MIN = 0.90
PLANT_FLOOR = 10
RATE_PCTL = 0.95
SHARED_MAX = 0.01


def agree_rate(text: str):
    """(rate, glyph findings, pairs) over a judge output's text-agreeing lines, or None where it has none (or is no
    measurement: scan route, FONT_UNMAPPED, no JUDGE1; nor a mapped page's: OK_STANDIN, set in a stand-in family)"""
    if ("scan route" in text or re.search(r"^STATUS (?:FONT_UNMAPPED|OK_STANDIN)$", text, re.M)
            or not re.search(r"^JUDGE1", text, re.M)):
        return None
    G, U = collections.defaultdict(list), collections.Counter()
    for ln in text.splitlines():
        p = ln.split()
        if len(p) > 1 and p[1].startswith("L") and p[0] in ("G", "U"):
            i = int(p[1][1:])
            if p[0] == "G":
                G[i].append(p)
            else:
                U[i] += 1
    pairs = found = 0
    for i, gs in G.items():
        if U[i] or any(not J.one_character(p[2], p[3]) and p[2] != "&#xfffd;" for p in gs):
            continue
        pairs += len(gs)
        found += sum(1 for p in gs if p[-1] == "g")
    return (found / pairs, found, pairs) if pairs else None


def unpaired_page_glyphs(text: str) -> set:
    """the page glyphs a judge output left unpaired, by character and place (8 px cells)"""
    out = set()
    for ln in text.splitlines():
        p = ln.split()
        if len(p) > 5 and p[0] == "U" and p[2] == "A":
            out.add((p[3], round(int(p[4]) / 8), round(int(p[5]) / 8)))
    return out


def a_glyphs(text: str) -> int:
    m = re.search(r"\ba_glyphs (\d+)", text)
    return int(m[1]) if m else 0


def percentile(values: list, q: float) -> float:
    v = sorted(values)
    return v[min(len(v) - 1, int(q * len(v)))]


def decide(rec: dict, reference: float) -> tuple[bool, list]:
    """(admitted, reasons not) for one page's record, from its numbers alone"""
    why = []
    cols = rec["columns"]
    if not cols:
        why.append("no column judged")
    for col, c in sorted(cols.items()):
        if c.get("rate") is None:
            why.append("%s: no text-agreeing line" % col)
        elif c["rate"] > reference:
            why.append("%s: rate %.4f > %.4f" % (col, c["rate"], reference))
        n = sum(c["planted"].get(k, [0, 0])[1] for k in PLANT_KINDS)
        if n < PLANT_FLOOR:
            why.append("%s: %d plants of %s" % (col, n, "/".join(PLANT_KINDS)))
        for k in PLANT_KINDS:
            hit, tot = c["planted"].get(k, [0, 0])
            if tot and hit / tot < PLANT_MIN:
                why.append("%s: %s %d/%d" % (col, k, hit, tot))
    shared, glyphs = rec["shared_unpaired"]
    if glyphs and shared / glyphs > SHARED_MAX:
        why.append("shared unpaired %d/%d" % (shared, glyphs))
    return not why, why


def out_dir(runs: str, sname: str) -> str | None:
    for d in (os.path.join(runs, sname), os.path.join(os.path.dirname(runs), sname + "-" + os.path.basename(runs))):
        if os.path.isdir(d):
            return d
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--runs", required=True)
    ap.add_argument("--sets", nargs="+", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", default=J.ADMITTED)
    ap.add_argument("--seed", type=int, default=20261202)
    a = ap.parse_args(argv)
    import plant_errors as P
    work = os.path.abspath(a.work)
    rates, cand = [], []                             # mapped page-columns' rates; (set, page dir, key, pno, cols)
    for setdir in a.sets:
        sname = os.path.basename(setdir.rstrip("/"))
        runs = out_dir(a.runs, sname)
        if runs is None:
            continue
        for d in sorted(glob.glob(os.path.join(setdir, "*/"))):
            key = os.path.basename(d.rstrip("/"))
            if any(x in key for x in PRIVATE):
                continue
            outs = {c: os.path.join(runs, key + "-" + c, "judge.out") for c in COLUMNS}
            outs = {c: f for c, f in outs.items() if os.path.exists(f)}
            texts = {c: open(f, errors="replace").read() for c, f in outs.items()}
            if any(re.search(r"^STATUS (?:FONT_UNMAPPED|OK_STANDIN)$", t, re.M) for t in texts.values()):
                m = next(re.search(r"^# page (\d+)", t, re.M) for t in texts.values())
                cand.append((sname, d.rstrip("/"), key, int(m[1]) if m else 1, sorted(texts)))
            else:
                rates += [r[0] for r in map(agree_rate, texts.values()) if r]
    reference = percentile(rates, RATE_PCTL) if rates else 0.0
    # the candidates judged by the route (clean), then planted, in this process: the judge sets them all
    J.ADMIT_ALL = True
    links = os.path.join(work, "sets")
    jobs = []
    for sname, d, key, pno, cols in cand:
        os.makedirs(os.path.join(links, sname), exist_ok=True)
        ln = os.path.join(links, sname, key)
        if not os.path.lexists(ln):
            os.symlink(d, ln)
        for c in cols:
            peers = [os.path.join(d, x + ".lines.json") for x in cols if x != c]
            jobs.append((os.path.join(d, key + ".pdf"), pno, os.path.join(d, c + ".lines.json"),
                         os.path.join(work, "clean", sname, key + "-" + c), peers))
    if jobs:
        J.judge_batch(jobs, route="glyph", bwd=os.path.join(work, "batch"))
        P.main([os.path.join(links, s) for s in sorted({c[0] for c in cand})]
               + ["--clean", os.path.join(work, "clean"), "--out", os.path.join(work, "plant"), "--seed", str(a.seed)])
    book = json.load(open(os.path.join(work, "plant", "plants.json")))["plants"] if jobs else []
    planted = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0]))
    for sname, key, i, kind, before, after in book:
        p = os.path.join(work, "plant", "run", sname, key, "judge.out")
        if not os.path.exists(p):
            continue
        k = "swap" if kind.startswith("swap") else kind
        planted[key][k][1] += 1
        planted[key][k][0] += bool(P.judged(p)["lines"][i]["found"])
    pages = []
    for sname, d, key, pno, cols in cand:
        texts = {c: open(os.path.join(work, "clean", sname, key + "-" + c, "judge.out"), errors="replace").read()
                 for c in cols if os.path.exists(os.path.join(work, "clean", sname, key + "-" + c, "judge.out"))}
        shared = set.intersection(*(unpaired_page_glyphs(t) for t in texts.values())) if texts else set()
        rec = {"set": sname, "key": key, "page": pno,
               "sha256": hashlib.sha256(open(os.path.join(d, key + ".pdf"), "rb").read()).hexdigest(),
               "columns": {c: {"rate": None if agree_rate(t) is None else round(agree_rate(t)[0], 4),
                               "agree": None if agree_rate(t) is None else list(agree_rate(t)[1:]),
                               "planted": {k: v for k, v in sorted(planted[key + "-" + c].items())}}
                           for c, t in sorted(texts.items())},
               "shared_unpaired": [len(shared), max((a_glyphs(t) for t in texts.values()), default=0)]}
        rec["admitted"], rec["why_not"] = decide(rec, reference)
        pages.append(rec)
    doc = {"reference": {"rate_percentile": RATE_PCTL, "rate": round(reference, 4), "mapped_page_columns": len(rates)},
           "conditions": {"plant_min": PLANT_MIN, "plant_floor": PLANT_FLOOR, "plant_kinds": list(PLANT_KINDS),
                          "shared_max": SHARED_MAX},
           "pages": pages}
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, sort_keys=True)
        fh.write("\n")
    for r in pages:
        print("%-40s %s %s" % (r["key"], "ADMITTED" if r["admitted"] else "refused ", "; ".join(r["why_not"])))
    print("reference rate p%d %.4f over %d mapped page-columns" % (RATE_PCTL * 100, reference, len(rates)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
