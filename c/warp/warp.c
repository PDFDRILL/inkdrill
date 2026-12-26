/* warp: the scan judge's line warp (inkdrill/scanjudge.py warp_columns) as one C function, loaded by ctypes.
 *
 * The monotone map of rendered column profiles onto page column profiles by dynamic time warping, each rendered
 * column (row i) limited to page columns [lo[i], hi[i]). It is warp_columns' Python loop operation for operation:
 * the same cell cost, the same transitions in the same order with the same strict comparisons (so ties fall the
 * same way), the same end cell and the same backtrack. The result must be byte-identical to the Python version,
 * which tests/test_judge.py checks over random profiles, and that is why this file is compiled with
 * -ffp-contract=off: a fused multiply-add rounds once where Python rounds twice. ALGORITHM.md has its five lines.
 *
 * Profiles are (ink share, top, bottom) per column, top < 0 for an empty column. Returns 0, -1 when memory runs
 * out, -2 when a window leaves [0, m) (the caller then uses the Python version).
 */
#include <math.h>
#include <stdlib.h>

typedef struct {
    double *D;                                       /* the cheapest path's cost per window cell, inf if unreached */
    unsigned char *how;                              /* its last move: 0 start or none, 1 diagonal, 2 up, 3 left */
    long *at;                                        /* at[i]: row i's first cell */
} table_t;

/* a rendered column a against a page column b: ink share, plus top and bottom where both have ink, plus 0.5 where
 * only one has */
static double cell_cost(const double *a, const double *b)
{
    double e = fabs(a[0] - b[0]);
    if ((a[1] < 0) != (b[1] < 0))
        return e + 0.5;
    return a[1] >= 0 ? e + (fabs(a[1] - b[1]) + fabs(a[2] - b[2])) : e + 0.0;
}

/* row i of the table from row i - 1; whether any of its cells is reached */
static int fill_row(const table_t *T, int i, const double *fr, const double *fp, const int *lo, const int *hi,
                    double step)
{
    const double INF = INFINITY;
    int l = lo[i], h = hi[i];
    double *row = T->D + T->at[i];
    unsigned char *hw = T->how + T->at[i];
    const double *prow = i ? T->D + T->at[i - 1] : NULL;
    int pl = i ? lo[i - 1] : 0, ph = i ? (hi[i - 1] > lo[i - 1] ? hi[i - 1] : lo[i - 1]) : 0;
    double left = INF;
    int any = 0;
    for (int j = l; j < h; j++) {
        double c = cell_cost(fr + 3 * i, fp + 3 * j);
        if (i == 0 && j == 0) {
            left = c;
            row[0] = c, hw[0] = 0;
            any = 1;
            continue;
        }
        double best = INF, v;
        unsigned char t = 0;
        if (i && pl <= j - 1 && j - 1 < ph && prow[j - 1 - pl] < INF)
            best = prow[j - 1 - pl], t = 1;          /* diagonal */
        v = (i && pl <= j && j < ph ? prow[j - pl] : INF) + step;
        if (v < best)
            best = v, t = 2;                         /* rendered column advances alone */
        v = left + step;
        if (v < best)
            best = v, t = 3;                         /* page column advances alone */
        left = t ? best + c : INF;
        row[j - l] = left, hw[j - l] = t;
        any |= left < INF;
    }
    return any;
}

/* from the last reached row's best end cell (nearest the diagonal on equal cost) back to (0,0): the map is the mean
 * page column of each row's path cells, the diagonal for a row the path does not cross */
static void backtrack(const table_t *T, int last, int n, int m, const int *lo, const int *hi, double step, double k,
                      long *hsum, int *hcnt, double *map, int *cells, int *ncells)
{
    const double INF = INFINITY;
    int i = last, l = lo[i], diag = (int)(i * k), j = -1;
    if (diag > m - 1)
        diag = m - 1;
    double bestv = INF;
    for (int jj = l; jj < hi[i]; jj++) {
        double d = T->D[T->at[i] + jj - l];
        if (!(d < INF))
            continue;
        double v = d + step * abs(jj - diag);
        if (j < 0 || v < bestv)
            bestv = v, j = jj;
    }
    for (;;) {
        hsum[i] += j, hcnt[i] += 1;
        if (cells) {
            cells[2 * *ncells] = i, cells[2 * *ncells + 1] = j;
            *ncells += 1;
        }
        unsigned char t = T->how[T->at[i] + j - lo[i]];
        if (i == 0 && j == 0)
            break;
        if (t == 1)
            i -= 1, j -= 1;
        else if (t == 2)
            i -= 1;
        else
            j -= 1;
    }
    for (int x = 0; x < n; x++)
        map[x] = hcnt[x] ? (double)hsum[x] / hcnt[x] : x * k;
}

int warp_columns(int n, const double *fr, int m, const double *fp, const int *lo, const int *hi, double step,
                 double k, double *map, int *cells, int *ncells)
{
    *ncells = 0;
    table_t T = {0};
    T.at = malloc(sizeof(long) * ((size_t)n + 1));
    if (!T.at)
        return -1;
    long total = 0;
    for (int i = 0; i < n; i++) {
        if (hi[i] > lo[i] && (lo[i] < 0 || hi[i] > m)) {
            free(T.at);
            return -2;                               /* a window off the page line: refused, never read */
        }
        T.at[i] = total;
        if (hi[i] > lo[i])
            total += hi[i] - lo[i];
    }
    T.at[n] = total;
    T.D = malloc(sizeof(double) * (size_t)(total ? total : 1));
    T.how = malloc((size_t)(total ? total : 1));
    long *hsum = calloc((size_t)(n ? n : 1), sizeof(long));
    int *hcnt = calloc((size_t)(n ? n : 1), sizeof(int));
    int status = -1;
    if (T.D && T.how && hsum && hcnt) {
        int last = -1;                               /* the last row with a reached cell */
        for (int i = 0; i < n; i++)
            if (hi[i] > lo[i] && fill_row(&T, i, fr, fp, lo, hi, step))
                last = i;
        if (last < 0)
            for (int x = 0; x < n; x++)
                map[x] = x * k;
        else
            backtrack(&T, last, n, m, lo, hi, step, k, hsum, hcnt, map, cells, ncells);
        status = 0;
    }
    free(T.at), free(T.D), free(T.how), free(hsum), free(hcnt);
    return status;
}

/* ---- line_map: one line's column map, profiles and both passes (scanjudge.py _line_map_py; ALGORITHM.md) ---- */

/* per column of a w x H grid (0xFF ink): its inked pixels, its first and last inked row (-1 with none); one
 * row-major pass */
static void column_stats(const unsigned char *g, int w, int H, int *cnt, int *top, int *bot)
{
    for (int x = 0; x < w; x++)
        cnt[x] = 0, top[x] = -1, bot[x] = -1;
    for (int y = 0; y < H; y++) {
        const unsigned char *row = g + (size_t)y * w;
        for (int x = 0; x < w; x++)
            if (row[x] == 255) {
                cnt[x]++;
                if (top[x] < 0)
                    top[x] = y;
                bot[x] = y;
            }
    }
}

/* the profiles of the cells of s consecutive columns (the last cell shorter), column x standing for grid column
 * map[x] (map NULL: itself): ink share over the cell's pixels, topmost top and bottommost bottom as shares of H,
 * (0, -1, -1) with no ink. The count of cells */
static int cell_profiles(const int *cnt, const int *top, const int *bot, const int *map, int ncols, int s, int H,
                         double *out)
{
    int c = 0;
    for (int x0 = 0; x0 < ncols; x0 += s, c++) {
        long n = 0;
        int t = H, b = -1, len = 0;
        for (int x = x0; x < ncols && x < x0 + s; x++, len++) {
            int col = map ? map[x] : x;
            if (top[col] >= 0) {
                n += cnt[col];
                t = top[col] < t ? top[col] : t;
                b = bot[col] > b ? bot[col] : b;
            }
        }
        double *o = out + 3 * c;
        if (b >= 0)
            o[0] = (double)n / ((double)len * H), o[1] = (double)t / H, o[2] = (double)b / H;
        else
            o[0] = 0.0, o[1] = -1.0, o[2] = -1.0;
    }
    return c;
}

/* the fine windows: each coarse path cell (ci, cj) opens page columns [(cj - 2) s, (cj + 3) s) to the rendered
 * columns of cell ci */
static void path_windows(const int *cells, int ncells, int s, int Wr, int W, int *lo, int *hi)
{
    for (int x = 0; x < Wr; x++)
        lo[x] = W, hi[x] = 0;
    for (int t = 0; t < ncells; t++) {
        int ci = cells[2 * t], cj = cells[2 * t + 1];
        int l = (cj - 2) * s, h = (cj + 3) * s;
        l = l > 0 ? l : 0, h = h < W ? h : W;
        for (int x = ci * s; x < Wr && x < (ci + 1) * s; x++) {
            lo[x] = l < lo[x] ? l : lo[x];
            hi[x] = h > hi[x] ? h : hi[x];
        }
    }
    /* a column no path cell reaches keeps (W, 0): an empty window, as the Python's (0, 0) is to warp_columns */
}

/* rend: the rendered line, sw x H; xs: the rendered column of each of Wr page-scale columns; grid: the page line,
 * W x H. f receives the page column of each of the Wr columns. 0, -1 when memory runs out, -2 on a bad argument */
int line_map(const unsigned char *rend, int sw, const unsigned char *grid, int W, int H, const int *xs, int Wr, int s,
             int band, double step, double *f)
{
    if (sw < 1 || W < 1 || H < 1 || Wr < 1 || s < 1 || band < 0)
        return -2;
    for (int x = 0; x < Wr; x++)
        if (xs[x] < 0 || xs[x] >= sw)
            return -2;
    int nr = (Wr + s - 1) / s, np = (W + s - 1) / s, big = sw > W ? sw : W;
    big = big > Wr ? big : Wr;
    int *ia = malloc(sizeof(int) * ((size_t)6 * big + 2 * ((size_t)nr + np + 2) + 2 * (size_t)Wr + 2 * (size_t)nr));
    double *da = malloc(sizeof(double) * (3 * ((size_t)Wr + W + nr + np) + nr));
    if (!ia || !da) {
        free(ia), free(da);
        return -1;
    }
    int *rc = ia, *rt = rc + big, *rb = rt + big, *pc = rb + big, *pt = pc + big, *pb = pt + big;
    int *cells = pb + big, *wlo = cells + 2 * (nr + np + 2), *whi = wlo + Wr, *clo = whi + Wr, *chi = clo + nr;
    double *fr = da, *fp = fr + 3 * Wr, *cr = fp + 3 * W, *cp = cr + 3 * nr, *cmap = cp + 3 * np;
    column_stats(rend, sw, H, rc, rt, rb);
    column_stats(grid, W, H, pc, pt, pb);
    cell_profiles(rc, rt, rb, xs, Wr, s, H, cr);
    cell_profiles(pc, pt, pb, NULL, W, s, H, cp);
    for (int i = 0; i < nr; i++) {                   /* the coarse band about the diagonal j = i */
        clo[i] = i - band > 0 ? i - band : 0;
        chi[i] = i + band + 1 < np ? i + band + 1 : np;
    }
    int ncells = 0, nfine = 0;
    int st = warp_columns(nr, cr, np, cp, clo, chi, step, 1.0, cmap, cells, &ncells);
    if (st == 0) {
        path_windows(cells, ncells, s, Wr, W, wlo, whi);
        cell_profiles(rc, rt, rb, xs, Wr, 1, H, fr);
        cell_profiles(pc, pt, pb, NULL, W, 1, H, fp);
        st = warp_columns(Wr, fr, W, fp, wlo, whi, step, 1.0, f, NULL, &nfine);
    }
    free(ia), free(da);
    return st;
}
