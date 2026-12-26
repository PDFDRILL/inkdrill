# ALGORITHM.md

Five lines per C algorithm, written before its code (drillgroup contracts/code-doctrine.md, section 1).

## c/label/label.c: ink components (the scan judge's `components`)

1. Input: a 0xFF/0x00 mask, W x H. N is the mask's runs, maximal ink stretches of one row. Largest real value: a 600 dpi
   snippet set or a 300 dpi page, 29 Mpx, about 0.4 M runs (ibm50); the cost also reads every pixel once (memchr).
2. Algorithm: a run sweep with union-find. Each pair of consecutive rows is merged like two sorted lists, so the cost is
   O(pixels + N α(N)). One scan of the pixels; the run array grows by doubling.
3. Order: rows top to bottom, runs left to right. The two-row merge advances the run that ends first. Union keeps the lower
   run index as root, so a component's root is its first run in raster order.
4. Invariant: after rows 0..y, two runs share a root iff they are joined by an 8-connected chain inside rows 0..y. Each
   touching pair is counted as an edge exactly once, so per component cycles = edges - runs + 1 (nest's holes).
5. Edge cases (union, sort and sweep, growing array): an empty mask, no ink, one pixel, all ink; runs touching diagonally
   (lo = hi + 1) against a gap of one pixel; a U whose arms join at the foot, so the later root merges into the earlier;
   a ring (1), a figure eight (2); the same mask mirrored gives the mirrored result; the run array growing on exactly its
   capacity-th run; more components than the caller's capacity (refused, -2, never cut).

## c/warp/warp.c: the line warp (the scan judge's `warp_columns`)

1. Input: n rendered and m page column profiles, and per rendered column a window [lo, hi) of page columns. N is the
   window cells, the sum of hi - lo. Largest real value: a line of about 2500 columns, windows of about 40, 0.1 M cells.
2. Algorithm: dynamic time warping restricted to the windows (FastDTW's fine pass). It fills a cost table row by row and
   backtracks once. The cost is O(N + n + m).
3. Order: rows i ascending, columns j ascending within the window. A cell is reached from its diagonal, from the row
   above, or from its left neighbour, tested in that order with strict "<" (ties keep the earlier move).
4. Invariant: D[i][j] is the cheapest monotone path from (0,0) to (i,j) through window cells, or inf. The backtrack only
   follows moves into cells that are reached, so it ends at (0,0).
5. Edge cases (DP, geometry with a threshold): n = 1, m = 1; every window empty (the diagonal is kept); (0,0) outside the
   window (no path); an empty row between reached rows; equal costs (the tie order); a window outside [0, m) (refused, -2).
