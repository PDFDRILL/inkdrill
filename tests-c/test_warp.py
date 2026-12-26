"""c/warp/warp.c (build/libwarp.so): the scan judge's line warp, its edge cases by kind (drillgroup
contracts/code-doctrine.md, section 3: a table filled by dynamic programming, geometry with windows). Each case was
first seen red on a planted fault in warp.c, named beside it. The oracle is inkdrill/scanjudge.py's Python loop
(_warp_columns_py), which shares no code with the C; tests/test_judge.py holds the two equal on random profiles."""
import ctypes
import random
import sys

from clib_util import ROOT, load

sys.path.insert(0, str(ROOT))
from inkdrill import scanjudge                                      # noqa: E402
from inkdrill.scanjudge import _warp_columns_py                     # noqa: E402

LIB = load('libwarp.so')
D, I = ctypes.c_double, ctypes.c_int
LIB.warp_columns.restype = I
LIB.warp_columns.argtypes = [I, ctypes.POINTER(D), I, ctypes.POINTER(D), ctypes.POINTER(I), ctypes.POINTER(I), D, D,
                             ctypes.POINTER(D), ctypes.POINTER(I), ctypes.POINTER(I)]
LIB.line_map.restype = I
LIB.line_map.argtypes = [ctypes.c_char_p, I, ctypes.c_char_p, I, I, ctypes.POINTER(I), I, I, I, D, ctypes.POINTER(D)]
EMPTY = (0.0, -1.0, -1.0)


def warp(fr, fp, windows, step=0.3, k=None):
    """(status, map, path cells) from the C"""
    n, m = len(fr), len(fp)
    k = m / n if k is None else k
    out, cells, nc = (D * n)(), (I * (2 * (n + m + 2)))(), I(0)
    st = LIB.warp_columns(n, (D * (3 * n))(*[v for c in fr for v in c]), m, (D * (3 * m))(*[v for c in fp for v in c]),
                          (I * n)(*[w[0] for w in windows]), (I * n)(*[w[1] for w in windows]), step, k, out, cells,
                          ctypes.byref(nc))
    return st, list(out), [(cells[2 * t], cells[2 * t + 1]) for t in range(nc.value)]


def py(fr, fp, windows, step=0.3, k=None):
    cells = []
    return _warp_columns_py(fr, fp, 0, step, k, windows, cells), cells


def col(rnd):
    return EMPTY if rnd.random() < 0.3 else (rnd.random(), rnd.uniform(0, 10), rnd.uniform(10, 20))


def test_one_by_one():
    # fault: the start cell `i == 0 && j == 0` test dropped (the only cell is never reached)
    assert warp([(0.5, 1, 9)], [(0.2, 2, 8)], [(0, 1)]) == (0, [0.0], [(0, 0)])
    return 1


def test_every_window_empty_keeps_the_diagonal():
    # fault: the `last < 0` branch removed (the backtrack starts in a row with no reached cell)
    st, f, cells = warp([EMPTY] * 4, [EMPTY] * 8, [(0, 0)] * 4)
    assert (st, f, cells) == (0, [0.0, 2.0, 4.0, 6.0], [])
    return 1


def test_no_path_when_the_start_is_outside_its_window():
    # row 0's window starts at page column 1: nothing is reached, the map is the diagonal. fault: `any = 1` for every
    # cell of row 0 (a row of inf taken as reached)
    rnd = random.Random(2)
    fr, fp = [col(rnd) for _ in range(5)], [col(rnd) for _ in range(6)]
    win = [(1, 4)] + [(0, 6)] * 4
    st, f, cells = warp(fr, fp, win)
    assert st == 0 and cells == [] and (f, cells) == py(fr, fp, win)
    return 1


def test_an_empty_row_cuts_the_path():
    # row 2 has no window: rows 3.. are unreached, the path ends in row 1 and the rows after keep the diagonal.
    # fault: `ph` for an empty row taken as hi (a window [lo, hi) with hi < lo read backwards)
    rnd = random.Random(3)
    fr, fp = [col(rnd) for _ in range(6)], [col(rnd) for _ in range(9)]
    win = [(0, 4), (0, 5), (3, 3), (2, 7), (3, 8), (4, 9)]
    st, f, cells = warp(fr, fp, win)
    assert st == 0 and (f, cells) == py(fr, fp, win) and max(c[0] for c in cells) == 1
    assert f[2:] == [1.5 * x for x in range(2, 6)]
    return 1


def test_equal_costs_keep_the_earlier_move():
    # all columns alike and steps free: every move costs the same, so the strict `<` keeps the diagonal. The last
    # row's window is its diagonal cell alone, so the end cell is fixed and only the moves can tie.
    # fault: `v < best` -> `v <= best` for the up and the left moves
    n = 6
    win = [(0, n)] * (n - 1) + [(n - 1, n)]
    st, f, cells = warp([EMPTY] * n, [EMPTY] * n, win, step=0.0)
    assert st == 0 and cells == [(i, i) for i in range(n - 1, -1, -1)] and f == [float(i) for i in range(n)]
    assert (f, cells) == py([EMPTY] * n, [EMPTY] * n, win, step=0.0)
    # and the end cell: on equal cost the first column of the last row, as the Python loop takes it
    st, f, cells = warp([EMPTY] * n, [EMPTY] * n, [(0, n)] * n, step=0.0)
    assert cells[0] == (n - 1, 0) and (f, cells) == py([EMPTY] * n, [EMPTY] * n, [(0, n)] * n, step=0.0)
    return 3


def test_a_window_off_the_page_line_is_refused():
    # fault: the window check removed (a cell past the page line's last column is read)
    fr, fp = [EMPTY] * 3, [EMPTY] * 4
    assert warp(fr, fp, [(0, 2), (0, 5), (2, 4)])[0] == -2            # hi past m
    assert warp(fr, fp, [(-1, 2), (0, 3), (2, 4)])[0] == -2           # lo before 0
    assert warp(fr, fp, [(0, 2), (0, 4), (2, 4)])[0] == 0             # hi = m is the last column: accepted
    assert warp(fr, fp, [(0, 2), (9, 1), (2, 4)])[0] == 0             # an empty window anywhere is no cell
    return 4


def test_random_windows_equal_the_python_loop():
    # windows that meet, overlap, start late and end early, as the coarse pass gives them
    rnd = random.Random(5)
    for _ in range(300):
        n, m = rnd.randint(1, 30), rnd.randint(1, 30)
        fr, fp = [col(rnd) for _ in range(n)], [col(rnd) for _ in range(m)]
        win = []
        for i in range(n):
            a = rnd.randint(0, m)
            win.append((0, 0) if rnd.random() < 0.05 else (a, min(m, a + rnd.randint(0, 8))))
        win[0] = (0, max(1, win[0][1])) if rnd.random() < 0.9 else win[0]
        st, f, cells = warp(fr, fp, win)
        assert st == 0 and (f, cells) == py(fr, fp, win), (n, m, win)
    return 300


def line_c(rend, sw, grid, W, H, xs, s, band):
    f = (D * len(xs))()
    st = LIB.line_map(bytes(rend), sw, bytes(grid), W, H, (I * len(xs))(*xs), len(xs), s, band, scanjudge.WARP_STEP, f)
    return st, list(f)


def line_py(rend, sw, grid, W, H, xs, s, band):
    # the Python line map on the Python inner loop: no C in the oracle
    keep = scanjudge.WARP_CELL, scanjudge.warp_columns
    scanjudge.WARP_CELL, scanjudge.warp_columns = s, _warp_columns_py
    try:
        return 0, scanjudge._line_map_py(rend, sw, grid, W, H, xs, band)
    finally:
        scanjudge.WARP_CELL, scanjudge.warp_columns = keep


def grid_of(rnd, w, h, d):
    return bytes(255 if rnd.random() < d else 0 for _ in range(w * h))


def test_line_short_last_cells_and_repeated_columns():
    # Wr and W not multiples of s, a stretch repeating every rendered column (a line stretched to 2.5x).
    # fault: the short last cell's bound `x < ncols` dropped (it reads columns past the line)
    rnd = random.Random(7)
    n = 0
    for sw, W, H in ((10, 27, 9), (13, 41, 12), (7, 18, 5)):
        rend, grid = grid_of(rnd, sw, H, 0.4), grid_of(rnd, W, H, 0.4)
        xs = [min(sw - 1, int(x / 2.5)) for x in range(int(sw * 2.5))]
        for s in (4, 3):
            got = line_c(rend, sw, grid, W, H, xs, s, 3)
            assert got[0] == 0 and got == line_py(rend, sw, grid, W, H, xs, s, 3), (sw, W, s)
            n += 1
    return n


def test_line_no_ink_and_all_ink():
    # fault: a cell's length counted over its inked columns only (all ink unchanged, a half-inked line differs)
    n = 0
    for v in (0, 255):
        for sw, W, H in ((12, 15, 6), (5, 30, 4)):
            rend, grid = bytes([v]) * (sw * H), bytes([v]) * (W * H)
            xs = [min(sw - 1, x * sw // W) for x in range(W)]
            assert line_c(rend, sw, grid, W, H, xs, 4, 2) == line_py(rend, sw, grid, W, H, xs, 4, 2)
            n += 1
    rnd = random.Random(9)
    rend = bytes(255 if (p % 12) % 2 else 0 for p in range(12 * 6))      # every other column inked
    grid = grid_of(rnd, 20, 6, 0.5)
    xs = [x * 12 // 20 for x in range(20)]
    assert line_c(rend, 12, grid, 20, 6, xs, 4, 2) == line_py(rend, 12, grid, 20, 6, xs, 4, 2)
    return n + 1


def test_line_ink_on_the_first_and_last_row():
    # columns inked on row 0 and row H - 1 only: top 0 and bottom (H-1)/H. fault: the first inked row taken as the
    # last (`top[x] = y` on every inked row)
    rnd = random.Random(4)
    n = 0
    for _ in range(20):
        sw, W, H = rnd.randint(4, 20), rnd.randint(4, 30), rnd.randint(2, 9)
        rend = bytes(255 if (p // sw in (0, H - 1) and rnd.random() < 0.5) else 0 for p in range(sw * H))
        grid = bytes(255 if (p // W in (0, H - 1) and rnd.random() < 0.5) else 0 for p in range(W * H))
        xs = [min(sw - 1, x * sw // W) for x in range(W)]
        assert line_c(rend, sw, grid, W, H, xs, 4, 2) == line_py(rend, sw, grid, W, H, xs, 4, 2)
        n += 1
    return n


def test_line_unreached_rows_keep_the_diagonal():
    # a rendered line three times the page line's cells, band 1: the coarse path cannot reach its end, those
    # columns get an empty window and keep the diagonal. fault: the map of a row off the path `x * k` -> 0
    rnd = random.Random(6)
    sw, W, H = 30, 12, 5
    rend, grid = grid_of(rnd, sw, H, 0.5), grid_of(rnd, W, H, 0.5)
    xs = list(range(sw))
    st, f = line_c(rend, sw, grid, W, H, xs, 4, 1)
    assert st == 0 and (st, f) == line_py(rend, sw, grid, W, H, xs, 4, 1) and f[-1] == float(sw - 1)
    return 1


def test_line_cells_of_one_column():
    # s = 1: the coarse pass is already column by column. fault: windows clamped to W only for s > 1
    rnd = random.Random(8)
    for _ in range(30):
        sw, W, H = rnd.randint(2, 25), rnd.randint(2, 25), rnd.randint(2, 7)
        rend, grid = grid_of(rnd, sw, H, 0.4), grid_of(rnd, W, H, 0.4)
        xs = sorted(rnd.randrange(sw) for _ in range(rnd.randint(2, 30)))
        got = line_c(rend, sw, grid, W, H, xs, 1, 2)
        assert got[0] == 0 and got == line_py(rend, sw, grid, W, H, xs, 1, 2)
    return 30


def test_line_bad_arguments_are_refused():
    # fault: the argument checks removed (a stretch column past the rendered line is read)
    rend, grid = bytes(20), bytes(30)
    assert line_c(rend, 4, grid, 6, 5, [0, 1, 4], 4, 2)[0] == -2      # xs past sw
    assert line_c(rend, 4, grid, 6, 5, [0, -1, 2], 4, 2)[0] == -2     # xs before 0
    assert line_c(rend, 4, grid, 6, 5, [0, 1, 2], 0, 2)[0] == -2      # cells of no column
    assert line_c(rend, 4, grid, 6, 5, [0, 1, 3], 4, 2)[0] == 0       # the last column: accepted
    return 4


def test_line_random_lines_equal_the_python():
    rnd = random.Random(12)
    for _ in range(200):
        H, sw, W = rnd.randint(2, 20), rnd.randint(1, 80), rnd.randint(2, 100)
        d = rnd.choice([0.05, 0.3, 0.7])
        rend, grid = grid_of(rnd, sw, H, d), grid_of(rnd, W, H, d)
        xs = sorted(rnd.randrange(sw) for _ in range(rnd.randint(2, 110)))
        band = rnd.randint(1, 10)
        got = line_c(rend, sw, grid, W, H, xs, 4, band)
        assert got[0] == 0 and got == line_py(rend, sw, grid, W, H, xs, 4, band)
    return 200


if __name__ == "__main__":
    for name, f in sorted((k, v) for k, v in globals().items() if k.startswith("test_")):
        print("test_warp %s: ok (%d cases)" % (name[5:], f()))
