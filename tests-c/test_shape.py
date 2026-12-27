"""c/shape/shape.c (build/libshape.so): classify.normalise over component boxes of one mask, its edge cases by kind
(drillgroup contracts/code-doctrine.md, section 3: geometry with a threshold). Each case was first seen red on a planted
fault in shape.c, named beside it. The oracle is classify.normalise on the box's crop."""
import ctypes
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from clib_util import load                                    # noqa: E402
from inkdrill import classify                                 # noqa: E402
from inkdrill.raster import InkMask                           # noqa: E402

LIB = load('libshape.so')
LIB.shape_normalise.restype = ctypes.c_long
LIB.shape_normalise.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_int), ctypes.c_long,
                                ctypes.c_int, ctypes.POINTER(ctypes.c_uint64)]


def c_bits(w, h, data, boxes, grid=12):
    flat = [v for b in boxes for v in b]
    out = (ctypes.c_uint64 * (3 * max(len(boxes), 1)))(*([7] * (3 * max(len(boxes), 1))))
    n = LIB.shape_normalise(bytes(data), w, h, (ctypes.c_int * max(len(flat), 1))(*flat), len(boxes), grid, out)
    if n < 0:
        return n, list(out)
    return [out[3 * k] | out[3 * k + 1] << 64 | out[3 * k + 2] << 128 for k in range(n)]


def oracle(w, data, box, grid=12):
    x0, y0, x1, y1 = box
    return classify.normalise(InkMask(b"".join(bytes(data[y * w + x0:y * w + x1]) for y in range(y0, y1)),
                                      x1 - x0, y1 - y0), grid)


def check(name, w, h, data, boxes, grid=12):
    got = c_bits(w, h, data, boxes, grid)
    want = [oracle(w, data, b, grid) for b in boxes]
    assert got == want, (name, [hex(g) for g in got] if isinstance(got, list) else got, [hex(x) for x in want])


def mask(rows):
    return len(rows[0]), len(rows), bytes(255 if c == '#' else 0 for r in rows for c in r)


def main():
    rnd = random.Random(5)
    # an empty box: no bit (fault: the w == 0 || h == 0 guard removed -> a one-pixel cell read outside the box)
    w, h, d = mask(["##", "##"])
    check("empty boxes", w, h, d, [(1, 0, 1, 2), (0, 1, 2, 1)])
    # narrower and lower than the grid: cells repeat a column or row (faults: `x1 < x0 + 1` -> `x1 < x0`, and the
    # same for rows; a cell's first row skipped; bit order i*g + j)
    w, h, d = mask(["#....", ".....", "....#"])
    check("narrow and low", w, h, d, [(0, 0, 5, 3), (4, 0, 5, 3), (0, 2, 5, 3)])
    # a 1 x 1 box, ink and not
    check("one pixel", w, h, d, [(0, 0, 1, 1), (1, 1, 2, 2)])
    # ink only in the last row, only in the last column, beside a box that leaves it out (fault: the row scan's
    # `x < x1` -> `<=`, reading the column past the box)
    w, h, d = mask(["..........................", "..........................", "#########################."])
    check("last row", w, h, d, [(0, 0, 26, 3), (0, 0, 25, 3)])
    rows = ["." * 30 + "#"] * 31
    w, h, d = mask(rows)
    check("last column only", w, h, d, [(0, 0, 31, 31), (0, 0, 30, 31)])
    # all ink
    w, h, d = 40, 30, b"\xff" * 1200
    check("all ink", w, h, d, [(0, 0, 40, 30), (7, 3, 19, 30)])
    # boxes at the mask's four edges and many random boxes on random masks, grids 1, 5, 12 and 13
    for t in range(300):
        w, h = rnd.randint(1, 90), rnd.randint(1, 90)
        dens = rnd.choice([0.01, 0.1, 0.5, 0.9])
        d = bytes(rnd.choice((255, 1, 128)) if rnd.random() < dens else 0 for _ in range(w * h))
        boxes = []
        for _ in range(rnd.randint(1, 6)):
            x0, y0 = rnd.randint(0, w), rnd.randint(0, h)
            boxes.append((x0, y0, rnd.randint(x0, w), rnd.randint(y0, h)))
        boxes.append((0, 0, w, h))
        check("random %d" % t, w, h, d, boxes, rnd.choice([12, 12, 1, 5, 13]))
    # refusals: a box past the mask, inverted, negative; a grid over 192 bits. Nothing written. And the accepting side:
    # a box flush with the mask's end passes (fault: `b[2] > W` -> `>= W`)
    w, h, d = mask(["###", "###"])
    for bad in [(0, 0, 4, 2), (0, 0, 3, 3), (2, 0, 1, 2), (-1, 0, 2, 2)]:
        n, out = c_bits(w, h, d, [bad])
        assert n == -1 and out == [7, 7, 7], ("refused", bad, n, out)
    n, out = c_bits(w, h, d, [(0, 0, 3, 2)], grid=14)
    assert n == -1 and out == [7, 7, 7], ("grid 14 refused", n)
    check("flush box accepted", w, h, d, [(0, 0, 3, 2)])
    print("test_shape: ok")


if __name__ == "__main__":
    main()
