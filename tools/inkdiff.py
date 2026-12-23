#!/usr/bin/env python3
"""inkdiff — diff for mathematical ink.

Given original.png and candidate.png of one equation object, say WHERE the
two differ, WHAT kind of difference it is, and WHICH blobs participate —
never merely a number.

Topology comes from GLYPHDRILL3 (gd3-adapter | gd3-core, schema
glyphdrill3/topology/1). The matching is a sequence alignment of blob
groups per row (insertion / deletion / substitution / one-to-many merge),
resynchronizing after every gap; scanjudge.mapped() supplied the
extent-mapping and centre-test ideas, gd3_tree_distance is the level-3
refinement hook for suspicious pairs (see README §12 of the audit).

usage:
    inkdiff original.png candidate.png --json diff.json --svg diff.svg
    inkdiff a.tree.json b.tree.json ...        (trees directly)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import subprocess
import sys

GD3 = pathlib.Path(os.environ.get('GLYPHDRILL3', pathlib.Path.home() / 'GLYPHDRILL3'))
MIN_AREA = 20
SUB_DIST = 0.62          # normalized distance above which a pair is a
                         # shape_conflict (substitution), not a match
GAP_COST = 0.9           # delete/insert unit cost


def sha256(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def tree_for_png(png):
    """Raw GLYPHDRILL3 topology export — no recognition, no despeckling,
    nothing that could hide the small discrepancy we want to measure."""
    out = subprocess.run(['magick', 'identify', '-format', '%w %h', str(png)],
                         capture_output=True, text=True, check=True).stdout.split()
    w, h = out[0], out[1]
    gray = subprocess.run(['magick', str(png), '-colorspace', 'Gray',
                           '-depth', '8', 'gray:-'], capture_output=True, check=True).stdout
    ad = subprocess.run([str(GD3 / 'build/gd3-adapter'), w, h, '154'],
                        input=gray, capture_output=True, check=True).stdout
    core = subprocess.run([str(GD3 / 'build/gd3-core')], input=ad,
                          capture_output=True, check=True).stdout
    tree = json.loads(core.decode())
    try:
        from PIL import Image
        with Image.open(png) as im:
            tree['dpi'] = float((im.info.get('dpi') or (72.0, 72.0))[0])
    except Exception:
        tree['dpi'] = 72.0
    return tree


def blobs(tree):
    """Ink regions with geometry and hole count (children of children)."""
    kids = {}
    for r in tree['regions']:
        p = r.get('parent')
        if p is not None:
            kids.setdefault(p, []).append(r['id'])
    out = []
    for r in tree['regions']:
        if r['polarity'] != 'ink' or r['area'] < MIN_AREA:
            continue
        holes = sum(1 for c in kids.get(r['id'], [])
                    if tree['regions'][c]['polarity'] == 'white'
                    and not tree['regions'][c].get('touches_border'))
        out.append(dict(id=r['id'], x0=r['bbox'][0], y0=r['bbox'][1],
                        x1=r['bbox'][2], y1=r['bbox'][3], area=r['area'],
                        cx=r['centroid'][0], cy=r['centroid'][1],
                        holes=holes, depth=r.get('depth', 0)))
    return out


def _norm_one(bs, x0, base, sx):
    return [dict(b, x0=(b['x0'] - x0) * sx, y0=(b['y0'] - base) * sx,
                 x1=(b['x1'] - x0) * sx, y1=(b['y1'] - base) * sx,
                 cx=(b['cx'] - x0) * sx, cy=(b['cy'] - base) * sx)
            for b in bs]


def _origin(bs):
    """(x0, baseline) of one blob set; baseline = median bottom of the tall
    blobs (math axis stable across variants)."""
    if not bs:
        return 0.0, 0.0
    x0 = min(b['x0'] for b in bs)
    hs = sorted(b['y1'] - b['y0'] for b in bs)
    med_h = hs[len(hs) // 2] or 1
    tall = [b for b in bs if b['y1'] - b['y0'] >= 0.5 * med_h]
    ys = sorted(b['y1'] for b in (tall or bs))
    return x0, ys[len(ys) // 2]


def _med_height(bs):
    hs = sorted(b['y1'] - b['y0'] for b in bs)
    return (hs[len(hs) // 2] if hs else 1) or 1


def _xheight_robust(bs):
    """Median height of the x-band: heights within [0.5,1.5]x the 75th
    percentile. Stable for real equations (hundreds of blobs) and equalizes
    the DOCUMENT font size against our fixed 12pt render."""
    if not bs:
        return 1.0
    hs = sorted(b['y1'] - b['y0'] for b in bs)
    p75 = hs[int(0.75 * (len(hs) - 1))] or 1
    band = sorted(h for h in hs if 0.5 * p75 <= h <= 1.5 * p75)
    if not band:
        return p75
    return band[len(band) // 2] or 1


def _xheight(bs):
    """Median height of the x-height band: blobs whose height is within
    [0.6, 1.4]x the median height. Robust to extra content (a `(12)` joins
    the band without moving its median) and to bars/dots outside it."""
    if not bs:
        return 1.0
    hs = sorted(b['y1'] - b['y0'] for b in bs)
    med = hs[len(hs) // 2] or 1
    band = [b['y1'] - b['y0'] for b in bs if 0.6 * med <= b['y1'] - b['y0'] <= 1.4 * med]
    if not band:
        band = [h for h in hs if h >= 0.6 * med] or hs
    band.sort()
    return band[len(band) // 2] or 1


def normalize_pair(A0, B0, ref_extent, dpi_a=300.0, dpi_b=300.0):
    """PHYSICAL normalization: pixels -> PDF points via each image's own dpi
    (gs embeds pHYs), then one shared unit EXTENT/500 per point. Positions
    become directly comparable across dpi AND across content differences —
    extent-based scaling compressed the equation when one side carried a
    `(12)` and paired `c` with `(`. Left ink origin and baseline are still
    translated away (layout of the page must not matter)."""
    ax0, abase = _origin(A0)
    bx0, bbase = _origin(B0)
    if not dpi_a or not dpi_b:
        dpi_a = dpi_b = 300.0
    unit = ref_extent / 500.0                      # 1 pt = 2 units
    sa = unit * 72.0 / dpi_a
    sb = unit * 72.0 / dpi_b
    # font-size registration: the crop carries the DOCUMENT's size, the
    # render our fixed 12pt — match x-heights before comparing positions
    xa = _xheight_robust(A0) * sa
    xb = _xheight_robust(B0) * sb
    if xa > 0 and xb > 0:
        k = xa / xb
        sb *= k
        sby_note = k
    else:
        sby_note = 1.0
    A, B = _norm_one(A0, ax0, abase, sa), _norm_one(B0, bx0, bbase, sb)
    # vertical registration for multi-line equations: the crop carries the
    # DOCUMENT's line pitch, the render our 12pt baselineskip — without a y
    # scale, rows drift apart and row alignment degenerates into
    # rowdel/rowins cascades (measured: 352 vs 221 units on a 6-line eq)
    def _span(bs, key):
        vs = sorted(b[key] for b in bs)
        return vs[0], vs[-1]
    if len(A) >= 3 and len(B) >= 3:
        a0, a1 = _span(A, 'cy')
        b0, b1 = _span(B, 'cy')
        ra, rb = a1 - a0, b1 - b0
        if ra > 40 and rb > 40:
            ys = max(0.6, min(1.8, ra / rb))
            mid = (a0 + a1) / 2 - (b0 + b1) / 2 * ys
            B = [dict(b, y0=b['y0'] * ys + mid, y1=b['y1'] * ys + mid,
                      cy=b['cy'] * ys + mid) for b in B]
    return (A, B, sa, sb)


EXTENT = 1000.0


def rows(bs, gap_frac=0.6):
    """Cluster into baselines: sort by y, new row when the vertical gap
    exceeds a fraction of the median height."""
    if not bs:
        return []
    hs = sorted(b['y1'] - b['y0'] for b in bs)
    med = hs[len(hs) // 2] or 1
    out, cur, last = [], [], None
    for b in sorted(bs, key=lambda b: b['cy']):
        if last is not None and b['cy'] > last + gap_frac * med:
            out.append(cur)
            cur = []
        cur.append(b)
        last = b['cy']
    if cur:
        out.append(cur)
    for r in out:
        r.sort(key=lambda b: b['x0'])
    return out


POS_MAX = 0.15    # a pair must sit in the same slot (normalized centres)
SHAPE_CAP = 1.0
GAP = 0.9


def split_dist(a, b):
    """(pos, shape): position decides WHETHER they may pair, shape decides
    whether it is a match or a shape_conflict."""
    pos = ((a['cx'] - b['cx']) ** 2 + (a['cy'] - b['cy']) ** 2) ** 0.5 / EXTENT
    size = abs((a['x1'] - a['x0']) - (b['x1'] - b['x0'])) / EXTENT
    wa, ha = a['x1'] - a['x0'], a['y1'] - a['y0'] + 1
    wb, hb = b['x1'] - b['x0'], b['y1'] - b['y0'] + 1
    aspect = min(abs(wa / ha - wb / hb) * 0.15, 0.45)
    area = abs(a['area'] - b['area']) / max(a['area'], b['area'], 1)
    holes = abs(a['holes'] - b['holes']) * 0.4
    shape = min(size + aspect + 0.5 * area + holes, SHAPE_CAP)
    return pos, shape


def dist(a, b):
    pos, shape = split_dist(a, b)
    return pos * 2 + shape


def union(a_list):
    x0 = min(a['x0'] for a in a_list)
    y0 = min(a['y0'] for a in a_list)
    x1 = max(a['x1'] for a in a_list)
    y1 = max(a['y1'] for a in a_list)
    area = sum(a['area'] for a in a_list)
    holes = sum(a['holes'] for a in a_list)
    cx = sum(a['cx'] for a in a_list) / len(a_list)
    cy = sum(a['cy'] for a in a_list) / len(a_list)
    return dict(x0=x0, y0=y0, x1=x1, y1=y1, area=area, holes=holes, cx=cx, cy=cy,
                id=[a['id'] for a in a_list])


def align_row(A, B):
    """DP alignment: match/substitute, delete, insert, and one-to-many merge
    (a candidate blob covering up to 3 consecutive originals). Returns ops."""
    n, m = len(A), len(B)
    INF = float('inf')
    D = [[INF] * (m + 1) for _ in range(n + 1)]
    P = [[None] * (m + 1) for _ in range(n + 1)]
    D[0][0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            if D[i][j] == INF:
                continue
            d = D[i][j]
            if i < n and j < m:
                pos, shape = split_dist(A[i], B[j])
                if pos <= POS_MAX:
                    c = d + pos * 2 + shape
                    if c < D[i + 1][j + 1]:
                        D[i + 1][j + 1], P[i + 1][j + 1] = c, ('pair', i, j, 1)
            if i < n and j < m:
                for k in (2, 3):
                    if i + k <= n:
                        u = union(A[i:i + k])
                        covered = all(
                            min(a['x1'], B[j]['x1']) - max(a['x0'], B[j]['x0'])
                            >= 0.55 * (a['x1'] - a['x0']) for a in A[i:i + k])
                        if covered and abs(B[j]['cy'] - u['cy']) < 0.5 * EXTENT:
                            pos, shape = split_dist(u, B[j])
                            c = d + pos * 2 + shape + 0.15 * (k - 1)
                            if pos <= POS_MAX * 2 and c < D[i + k][j + 1]:
                                D[i + k][j + 1], P[i + k][j + 1] = c, ('merge', i, j, k)
            if i < n:
                c = d + GAP
                if c < D[i + 1][j]:
                    D[i + 1][j], P[i + 1][j] = c, ('del', i, None, None)
            if j < m:
                c = d + GAP
                if c < D[i][j + 1]:
                    D[i][j + 1], P[i][j + 1] = c, ('ins', None, j, None)
    ops, i, j = [], n, m
    while i or j:
        op, pi, pj, k = P[i][j]
        if op == 'pair':
            ops.append(('pair', [A[i - 1]], [B[j - 1]]))
            i, j = i - 1, j - 1
        elif op == 'merge':
            ops.append(('merge', A[i - k:i], [B[j - 1]]))
            i, j = i - k, j - 1
        elif op == 'del':
            ops.append(('del', [A[i - 1]], []))
            i -= 1
        else:
            ops.append(('ins', [], [B[j - 1]]))
            j -= 1
    return ops[::-1]


def row_signature(r):
    if not r:
        return (0, 0)
    yc = (min(b['y0'] for b in r) + max(b['y1'] for b in r)) / 2
    return (round(yc / 40), len(r) // 3)


def align_rows(RA, RB):
    """Row-level alignment so a missing matrix row is a row deletion, not a
    cascade of per-blob insertions."""
    n, m = len(RA), len(RB)
    INF = float('inf')
    D = [[INF] * (m + 1) for _ in range(n + 1)]
    P = [[None] * (m + 1) for _ in range(n + 1)]
    D[0][0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            if D[i][j] == INF:
                continue
            d = D[i][j]
            if i < n and j < m:
                sa, sb = row_signature(RA[i]), row_signature(RB[j])
                c = d + (0.0 if sa == sb else 0.2 + abs(sa[0] - sb[0]) * 0.3
                         + abs(sa[1] - sb[1]) / EXTENT)
                if c < D[i + 1][j + 1]:
                    D[i + 1][j + 1], P[i + 1][j + 1] = c, ('row', i, j)
            if i < n:
                c = d + 1.2
                if c < D[i + 1][j]:
                    D[i + 1][j], P[i + 1][j] = c, ('rowdel', i, None)
            if j < m:
                c = d + 1.2
                if c < D[i][j + 1]:
                    D[i][j + 1], P[i][j + 1] = c, ('rowins', None, j)
    ops, i, j = [], n, m
    while i or j:
        op, pi, pj = P[i][j]
        if op == 'row':
            ops.append(('row', RA[i - 1], RB[j - 1]))
            i, j = i - 1, j - 1
        elif op == 'rowdel':
            ops.append(('rowdel', RA[i - 1], []))
            i -= 1
        else:
            ops.append(('rowins', [], RB[j - 1]))
            j -= 1
    return ops[::-1]


def role_of(a, b, row, label_x=None):
    """Classify the participating group: label (margin), superscript,
    subscript, fraction bar, or body."""
    ref = (b[0] if b else a[0])
    ys = sorted(x['cy'] for x in row) or [ref['cy']]
    med = ys[len(ys) // 2]
    x0 = min((x['x0'] for x in row), default=0)
    # margin first (audit §13): an unmatched group beyond the OTHER side's
    # content is a LABEL, judged before any vertical role
    if label_x is not None and all(x['cx'] > label_x
                                   for x in (list(a) + list(b))):
        return 'label'
    hh = max((x['y1'] - x['y0'] for x in row), default=1)
    if ref['cy'] < med - 0.30 * hh:
        return 'superscript'
    if ref['cy'] > med + 0.30 * hh:
        return 'subscript'
    if a and (a[0]['x1'] - a[0]['x0']) > 3 * (a[0]['y1'] - a[0]['y0'] + 1) \
            and a[0]['y1'] - a[0]['y0'] < 0.12 * hh + 3:
        return 'fraction-bar'
    return 'body'


def diff(ta, tb, meta_a=None, meta_b=None):
    A0 = blobs(ta)
    B0 = blobs(tb)
    A, B, sax, sbx = normalize_pair(A0, B0, EXTENT,
                                    ta.get('dpi', 300.0), tb.get('dpi', 300.0))
    say = sax
    sby = sbx
    amap = {b['id']: b for b in A0}
    bmap = {b['id']: b for b in B0}
    RA, RB = rows(A), rows(B)
    # drift calibration: fonts space glyphs differently and the drift
    # ACCUMULATES along a row — a single global offset is not enough
    # (measured: known-good stayed suspect). Estimate one offset PER ROW
    # from a first alignment pass, then re-align corrected rows.
    def _row_offsets(RA, RB):
        offs = []
        for op, ra, rb in align_rows(RA, RB):
            if op != 'row':
                offs.append(0.0)
                continue
            pairs = []
            for kind, ag, bg in align_row(ra, rb):
                if kind in ('pair', 'merge'):
                    pairs.append(union(ag)['cx'] - bg[0]['cx'])
            offs.append(sorted(pairs)[len(pairs) // 2] if len(pairs) >= 3
                        else 0.0)
        return offs
    row_ops = []
    for op, ra, rb in align_rows(RA, RB):
        if op == 'row':
            pairs = []
            for kind, ag, bg in align_row(ra, rb):
                if kind in ('pair', 'merge'):
                    pairs.append(union(ag)['cx'] - bg[0]['cx'])
            if len(pairs) >= 3:
                o = sorted(pairs)[len(pairs) // 2]
                if abs(o) > 15:
                    rb = [dict(b, x0=b['x0'] + o, x1=b['x1'] + o,
                               cx=b['cx'] + o) for b in rb]
        row_ops.append((op, ra, rb))
    # placeholder; label limits computed after alignment from matched blobs
    lim_a = lim_b = None
    entries = []
    counts = dict(matched=0, missing=0, additional=0, substituted=0, merged=0)
    matched_right_a = matched_right_b = 0.0
    nr_a = [0.0]
    nr_b = [0.0]
    for op, ra, rb in row_ops:
        if op == 'rowdel':
            for a in ra:
                entries.append(dict(kind='missing', original_ids=[a['id']],
                                    candidate_ids=[], _a=[a], _b=[], _row=ra))
                counts['missing'] += 1
            continue
        if op == 'rowins':
            for b in rb:
                entries.append(dict(kind='additional', original_ids=[],
                                    candidate_ids=[b['id']], _a=[], _b=[b], _row=rb))
                counts['additional'] += 1
            continue
        for kind, ag, bg in align_row(ra, rb):
            if kind == 'del':
                entries.append(dict(kind='missing', original_ids=[ag[0]['id']],
                                    candidate_ids=[], _a=ag, _b=[], _row=ra))
                counts['missing'] += 1
            elif kind == 'ins':
                entries.append(dict(kind='additional', original_ids=[],
                                    candidate_ids=[bg[0]['id']], _a=[], _b=bg, _row=rb))
                counts['additional'] += 1
            else:
                u = union(ag)
                b = bg[0]
                dd = dist(u, b)
                pos, shape = split_dist(u, b)
                if shape <= SUB_DIST and pos <= POS_MAX * 2:
                    counts['matched'] += 1
                    matched_right_a = max(matched_right_a,
                                          max(x['cx'] for x in ag))
                    matched_right_b = max(matched_right_b, b['cx'])
                    nat_a = max(matched_right_a, 0) and max(
                        amap[a['id']]['cx'] for a in ag)
                    nat_b = max(bmap[b['id']]['cx'] for b in bg)
                    nr_a[0] = max(nr_a[0], nat_a)
                    nr_b[0] = max(nr_b[0], nat_b)
                    if kind == 'merge':
                        counts['merged'] += 1
                        entries.append(dict(kind='merged', original_ids=u['id'],
                                            candidate_ids=[b['id']],
                                            distance=round(dd, 3),
                                            _a=ag, _b=bg, _row=ra))
                else:
                    counts['substituted'] += 1
                    entries.append(dict(kind='shape_conflict',
                                        original_ids=u['id'], candidate_ids=[b['id']],
                                        distance=round(dd, 3),
                                        _a=ag, _b=bg, _row=ra,
                                        note='shape differs; NOT proof of a wrong '
                                             'transcription (fonts differ too)'))
    # phase 2: label limits from the right edge of the MATCHED content
    for e in entries:
        if e['kind'] in ('merged', 'shape_conflict'):
            matched_right_a = max(matched_right_a, max(x['cx'] for x in e['_a']))
            matched_right_b = max(matched_right_b, max(x['cx'] for x in e['_b']))
            nr_a[0] = max(nr_a[0], max(amap[i]['cx'] for i in e['original_ids']))
            nr_b[0] = max(nr_b[0], max(bmap[i]['cx'] for i in e['candidate_ids']))
    # labels are judged in NATIVE coordinates: extent normalization compresses
    # the physical margin gap when one side carries extra content
    def _med_w0(bs):
        ws = sorted(b['x1'] - b['x0'] for b in bs)
        return ws[len(ws) // 2] if ws else 10
    mw_a = _med_w0(A0)
    mw_b = _med_w0(B0)
    lim_a = nr_b[0] + 1.5 * mw_b   # native frame of B (for additional)
    lim_b = nr_a[0] + 1.5 * mw_a   # native frame of A (for missing)
    differences = []
    for e in entries:
        kind = e['kind']
        a_, b_, row = e.pop('_a'), e.pop('_b'), e.pop('_row')
        if kind == 'missing':
            x = a_[0]
            e['bbox_original'] = [round(x['x0'] / sax), round(x['y0'] / say),
                                  round(x['x1'] / sax), round(x['y1'] / say)]
            if amap[x['id']]['cx'] > lim_b:
                e['role'] = 'label'
            else:
                e['role'] = role_of(a_, b_, row, None)
        elif kind == 'additional':
            x = b_[0]
            e['bbox_candidate'] = [round(x['x0'] / sbx), round(x['y0'] / sby),
                                   round(x['x1'] / sbx), round(x['y1'] / sby)]
            if bmap[x['id']]['cx'] > lim_a:
                e['role'] = 'label'
            else:
                e['role'] = role_of(a_, b_, row, None)
        elif kind == 'shape_conflict':
            u, bb = union(a_), b_[0]
            e['bbox_original'] = [round(u['x0'] / sax), round(u['y0'] / say),
                                  round(u['x1'] / sax), round(u['y1'] / say)]
            e['bbox_candidate'] = [round(bb['x0'] / sbx), round(bb['y0'] / sby),
                                   round(bb['x1'] / sbx), round(bb['y1'] / sby)]
            e['role'] = role_of(a_, b_, row, None)
        else:
            e['role'] = role_of(a_, b_, row, None)
        differences.append(e)
    return dict(schema='inkdiff/4', counts=counts, differences=differences,
                normalization=dict(extent=EXTENT,
                                   original=dict(scale=[sax, say], blobs=len(A0),
                                                tree=meta_a),
                                   candidate=dict(scale=[sbx, sby], blobs=len(B0),
                                                  tree=meta_b)))


def diff_svg(ta, tb, result, path):
    """Parallel view; ONLY unmatched or conflicting regions highlighted:
    red = original-only, blue = candidate-only, orange = conflict."""
    W = max(ta['width'], tb['width'])
    H = ta['height'] + tb['height'] + 20
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}"'
           f' viewBox="0 0 {W} {H}">',
           '<rect width="100%" height="100%" fill="#fff"/>']
    for pol, tree, yoff in (('ink', ta, 0), ('ink', tb, ta['height'] + 20)):
        ids = {r['id'] for r in tree['regions'] if r['polarity'] == pol}
        tiles = [f'M{x0} {y0 + yoff}h{x1 - x0}v{y1 - y0}h-{x1 - x0}z'
                 for x0, y0, x1, y1, rid in tree['rectangles'] if rid in ids]
        out.append(f'<path fill="#222" d="{" ".join(tiles)}"/>')
    for d in result['differences']:
        color = {'missing': '#dc2626', 'additional': '#2563eb',
                 'merged': '#f59e0b', 'shape_conflict': '#f59e0b'}[d['kind']]
        for key, yoff, tree in ((d.get('bbox_original'), 0, ta),
                                (d.get('bbox_candidate'), ta['height'] + 20, tb)):
            if not key:
                continue
            x0, y0, x1, y1 = key
            out.append(f'<rect x="{x0}" y="{y0 + yoff}" width="{max(x1 - x0, 6)}"'
                       f' height="{max(y1 - y0, 6)}" fill="none" stroke="{color}"'
                       f' stroke-width="2"/>')
    out.append('</svg>')
    pathlib.Path(path).write_text('\n'.join(out), encoding='utf-8')


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('a')
    p.add_argument('b')
    p.add_argument('--json', default='diff.json')
    p.add_argument('--svg', default='diff.svg')
    p.add_argument('--trees', action='store_true', help='inputs are tree JSON files')
    a = p.parse_args(argv)
    if a.trees:
        ta = json.loads(pathlib.Path(a.a).read_text())
        tb = json.loads(pathlib.Path(a.b).read_text())
        meta = [None, None]
    else:
        ta, tb = tree_for_png(a.a), tree_for_png(a.b)
        meta = [sha256(a.a), sha256(a.b)]
    res = diff(ta, tb, meta[0], meta[1])
    res['inputs'] = dict(a=a.a, b=a.b,
                         a_sha256=meta[0], b_sha256=meta[1])
    pathlib.Path(a.json).write_text(json.dumps(res, indent=1) + '\n',
                                    encoding='utf-8')
    diff_svg(ta, tb, res, a.svg)
    print(json.dumps(res['counts']))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
