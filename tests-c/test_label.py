"""c/label/label.c (build/liblabel.so): the scan judge's ink components, its edge cases by kind (drillgroup
contracts/code-doctrine.md, section 3: union, sort and sweep, growing array). Each case was first seen red on a
planted fault in label.c, named beside it. The oracle for boxes, areas and order is a flood fill sharing no code with
the run sweep; holes are stated by hand on fixtures. tests/test_judge.py holds the library equal to nest.ink_only."""
import ctypes
import random

from clib_util import load

LIB = load('liblabel.so')
LIB.label_components_from.restype = ctypes.c_long
LIB.label_components_from.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_int),
                                      ctypes.c_long, ctypes.c_long]
BIG = 1 << 20


def label(w, h, data, cap=4096, first=BIG):
    out = (ctypes.c_int * (6 * max(cap, 1)))()
    n = LIB.label_components_from(bytes(data), w, h, out, cap, first)
    return n if n < 0 else [tuple(out[6 * t:6 * t + 6]) for t in range(n)]


def mask(rows):
    return len(rows[0]), len(rows), bytes(255 if c == '#' else 0 for r in rows for c in r)


def flood(w, h, data):
    """8-connected ink components by flood fill: [(x0, y0, x1, y1, area)] in raster order of first pixel"""
    seen, comps = bytearray(w * h), []
    for p in range(w * h):
        if data[p] and not seen[p]:
            seen[p], stack, xs, ys = 1, [p], [], []
            while stack:
                q = stack.pop()
                x, y = q % w, q // w
                xs.append(x), ys.append(y)
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        u, v = x + dx, y + dy
                        if 0 <= u < w and 0 <= v < h and data[v * w + u] and not seen[v * w + u]:
                            seen[v * w + u] = 1
                            stack.append(v * w + u)
            comps.append((min(xs), min(ys), max(xs), max(ys), len(xs)))
    return comps


def test_empty_blank_one_all():
    # fault: `return ncomp` replaced by `return ncomp ? ncomp : 1` -> the empty and blank cases
    assert label(0, 0, b'') == []
    assert label(5, 3, bytes(15)) == []
    assert label(1, 1, b'\xff') == [(0, 0, 0, 0, 1, 0)]
    assert label(7, 5, b'\xff' * 35) == [(0, 0, 6, 4, 35, 0)]   # fault: area `+ 1` dropped
    return 4


def test_diagonal_touch_joins_a_gap_does_not():
    # fault: `run[b].hi + 1` -> `run[b].hi` (4-connected) and -> `run[b].hi + 2` (one pixel of gap joins)
    assert label(*mask(['#..', '.#.'])) == [(0, 0, 1, 1, 2, 0)]          # lo = hi + 1, down to the right
    assert label(*mask(['.#.', '#..'])) == [(0, 0, 1, 1, 2, 0)]          # and down to the left
    assert label(*mask(['#..', '..#'])) == [(0, 0, 0, 0, 1, 0), (2, 1, 2, 1, 1, 0)]
    assert label(*mask(['..#', '#..'])) == [(2, 0, 2, 0, 1, 0), (0, 1, 0, 1, 1, 0)]
    return 4


def test_a_later_root_merges_into_the_earlier():
    # the right arm's first pixel comes first; the left arm starts a component of its own and joins at the foot,
    # after a lone pixel's component was numbered. fault: the union always `up[ra] = rb` (no lower-index root)
    rows = ['....#..#',
            '#...#...',
            '#...#...',
            '#####...']
    assert label(*mask(rows)) == [(0, 0, 4, 3, 10, 0), (7, 0, 7, 0, 1, 0)]
    # and the edge counted once per touching pair, whichever run ends first. fault: `<` -> `>` in the two-row merge
    rows = ['##.##',
            '#####']
    assert label(*mask(rows)) == [(0, 0, 4, 1, 9, 0)]
    return 2


def test_holes_by_cycle_rank():
    # fault: cycles `- nv + 1` -> `- nv` (every count off by one); edges not counted for a run's second touch
    cases = [(['###', '#.#', '###'], 1),                                  # ring
             (['###', '#.#', '###', '#.#', '###'], 2),                    # figure eight
             (['#.#', '.#.', '#.#'], 0),                                  # an x: diagonal touches close no hole
             (['.#.', '#.#', '.#.'], 1),                                  # a diamond does: 4-connected background
             (['#....', '.#...', '..#..', '...#.', '....#'], 0)]          # a chain of five
    for rows, holes in cases:
        got = label(*mask(rows))
        assert len(got) == 1 and got[0][5] == holes, (rows, got)
    return len(cases)


def test_mirrored_masks_give_mirrored_components():
    # the same ink read right to left and bottom to top: the same components and holes, boxes mirrored
    rnd = random.Random(11)
    for _ in range(200):
        w, h = rnd.randint(1, 24), rnd.randint(1, 18)
        d = rnd.choice([0.1, 0.4, 0.6, 0.9])
        data = bytes(255 if rnd.random() < d else 0 for _ in range(w * h))
        flip = bytes(data[(h - 1 - p // w) * w + (w - 1 - p % w)] for p in range(w * h))
        a, b = label(w, h, data), label(w, h, flip)
        assert sorted((w - 1 - c[2], h - 1 - c[3], w - 1 - c[0], h - 1 - c[1], c[4], c[5]) for c in b) == sorted(a)
        assert [c[:5] for c in a] == flood(w, h, data)
    return 200


def test_the_run_array_grows_on_its_exact_run():
    # rows of k separate pixels: first - 1, first, first + 1 runs and ten times first; each equal to the run array
    # never grown. fault: the growth test `n == cap` -> `n > cap` (one run written past the end, seen by the
    # sanitizer and by the counts); `cap *= 2` without the realloc
    first = 8
    for runs in (first - 1, first, first + 1, 10 * first):
        w = 2 * runs
        data = bytes(255 if x % 2 == 0 else 0 for x in range(w)) * 3
        assert label(w, 3, data, first=first) == label(w, 3, data) and len(label(w, 3, data)) == runs
    assert label(1, 1, b'\xff', first=0) == -1                     # a first capacity of none is refused
    return 5


def test_more_components_than_room_is_refused_never_cut():
    # fault: `ncomp >= cap` -> `ncomp > cap` (one component written past the caller's room)
    w, h, data = mask(['#.#.#'])
    assert len(label(w, h, data, cap=3)) == 3
    assert label(w, h, data, cap=2) == -2
    assert label(w, h, data, cap=0) == -2
    return 3


if __name__ == "__main__":
    for name, f in sorted((k, v) for k, v in globals().items() if k.startswith("test_")):
        print("test_label %s: ok (%d cases)" % (name[5:], f()))
