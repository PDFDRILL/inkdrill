"""T-0179: the residuals of a PatentME run split by source and status (the gate-2-style report on the whole set).

    python3 tools/t0179_split.py ROWS.tsv [ROWS.tsv ...]      # bin/inkcmp-formula --out files, or a folder of them

Per source (mathml, p2t) and status: rows, rows with a residual, and the residual's quartiles. Then, over rows where
both readings have one: how often p2t's residual is below mathml's, and the medians side by side. A file that does
not start with inkcmp-formula's header is refused, so a stray file in a folder cannot pass unnoticed.
"""
import csv
import os
import statistics
import sys
from collections import defaultdict

FIELDS = ["batch", "page", "img_name", "source", "status", "reason", "face", "residual"]


def files(args):
    for a in args:
        if os.path.isdir(a):
            for root, _, names in os.walk(a):
                for n in sorted(names):
                    if n.endswith(".tsv"):
                        yield os.path.join(root, n)
        else:
            yield a


def q(v):
    if not v:
        return "-"
    if len(v) < 4:
        return "median %.4f" % statistics.median(v)
    a, b, c = statistics.quantiles(v, n=4)
    return "q1 %.4f  median %.4f  q3 %.4f" % (a, b, c)


def main(argv):
    by = defaultdict(list)
    count = defaultdict(int)
    row = defaultdict(dict)
    nfiles = 0
    for path in files(argv[1:]):
        with open(path, encoding="utf-8", newline="") as fh:
            r = csv.reader(fh, delimiter="\t")
            if next(r, None) != FIELDS:
                raise SystemExit("t0179_split: %s is not an inkcmp-formula rows file" % path)
            nfiles += 1
            for f in r:
                d = dict(zip(FIELDS, f))
                key = (d["source"], d["status"])
                count[key] += 1
                if d["residual"] != "NA":
                    v = float(d["residual"])
                    by[key].append(v)
                    row[(d["batch"], d["page"])][d["source"]] = v
    print("files %d, rows %d" % (nfiles, sum(count.values())))
    for key in sorted(count):
        print("%-7s %-14s rows %7d  scored %7d  %s" % (key[0], key[1], count[key], len(by[key]), q(by[key])))
    both = [(v["mathml"], v["p2t"]) for v in row.values() if "mathml" in v and "p2t" in v]
    if both:
        print("both scored %d: p2t below mathml in %d (%.1f %%); medians mathml %.4f, p2t %.4f"
              % (len(both), sum(p < m for m, p in both), 100 * sum(p < m for m, p in both) / len(both),
                 statistics.median(m for m, _ in both), statistics.median(p for _, p in both)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
